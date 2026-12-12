"""What the builder does with each job and on each sweep, through `Hands` it is given: the real
ones are root's steps on the server (`infra/server/profiles.py`), tests give fakes.

A build makes the Account's profile and cloud computer under a name it keeps on the job, so a
retry makes the same one; a failed attempt takes apart what it made before the next. A build that
still fails after `ATTEMPTS` (or `GIVE_UP_AFTER` from its queueing) is given up: a paid Plan is
refunded in full and cancelled, and the user is told. A lock stops the profile and puts its cloud
computer to sleep, its data kept until `KEPT_FOR` after the Plan ended; an unlock starts it again;
a delete takes it apart for good; forgetting deletes an Account its user deleted, with its Atlas.
The sweep queues those as Plans change, warns before deleting, emails each invited guest their
download link, a reminder and the end of their free week (`_tell_guests`), emails a user their
invite's phone page once for each time they ask (`_email_phone_pages`, tried again each sweep
while it fails, `PHONE_PAGE_TRIES` times at most), gives each inviter their days for every guest
whose week started and emails them (`_reward_inviters`, `atlas.builder.rewards`), tells a guest's
profile of their week and Slack what users told Esoteria (`guest_weeks`), offers room on a full
server to the waiting list in order, holds an invited guest's model calls once their Free week's
Model allowance is used up and lifts it once they pay or it is raised (`_mark_allowances`), and
tells Esoteria's Slack when Atlas's model can't be called and when that's over (`_mark_model`),
and when the server's disk is nearly full and when it isn't (`_mark_disk`).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from atlas.builder import guest_weeks, letters, rewards
from atlas.gateway import invite_pages
from atlas.gateway.accounts import Account, Accounts, profile_name_for
from atlas.gateway.invites import on_free_week
from atlas.gateway.jobs import Job
from atlas.gateway.plans import DAY, KEPT_FOR, Plan, ended_at, good
from atlas.gateway.settings import FREE_WEEK_MODEL_USD
from atlas.server_disk import DISK_FULL
from atlas.store import model_holds
from atlas.units import GIB

# The waits after each failed attempt; a build is given up after the last.
RETRY_AFTER = (60.0, 300.0, 900.0)
ATTEMPTS = len(RETRY_AFTER)
GIVE_UP_AFTER = 3600.0
# How long before deleting a Locked Account's data its user is warned.
WARN_BEFORE = 7 * DAY
# How long after joining a guest whose free week hasn't started is reminded, and how long before
# a free week's end its guest is told.
REMIND_AFTER = 18 * 3600.0
ENDING_SOON = 2 * DAY
# How many sweeps (one a minute) try to email a user their invite's phone page before the ask is
# dropped and Esoteria's Slack told: ten minutes outlasts a mail server's short outage, and a
# sender broken for longer doesn't try forever.
PHONE_PAGE_TRIES = 10
# The share of the server's room at which Esoteria's Slack hears it's filling.
NEARLY_FULL = 0.8
# What the builder has told of the model, by cause: a problem told, and one not seen at a sweep.
MODEL_PROBLEM = "model-problem:"
MODEL_UNSEEN = "model-unseen:"
# What the builder has told of a guest's used-up Model allowance: once per free week and allowance.
ALLOWANCE_USED = "allowance-used:"
# What the builder has told of the disk (full past `server_disk.DISK_FULL`, which the CloudWatch
# alarm emails of only once): when it went over, and when it was last said.
DISK_OVER = "disk:over"
DISK_SAID = "disk:said"
# Stripe's subscription statuses it may still charge.
_CHARGEABLE = frozenset({"active", "trialing", "past_due", "unpaid", "incomplete"})

log = logging.getLogger("atlas.builder")


@dataclass(frozen=True)
class ModelProblem:
    """Why a profile's model can't be called, in the server's words (`model_holds.Problem.cause`:
    the API and its key or account, never the user's words), and how many of its runs wait for
    it."""

    cause: str
    held: int


@dataclass(frozen=True)
class Disk:
    """The server's root filesystem: bytes in use, and bytes free to use (as `df` counts them)."""

    used: int
    free: int

    @property
    def share_used(self) -> float:
        return self.used / (self.used + self.free)


class Hands(guest_weeks.GuestHands, Protocol):
    """Root's steps on the server, each for one profile name."""

    def taken(self, name: str) -> bool:
        """Whether anything of a profile by that name exists: registered, a user, a home."""
        ...

    def make(self, name: str) -> None:
        """The profile and its cloud computer, its token held for the gateway, registered and
        running; raises when any step fails."""
        ...

    def unmake(self, name: str) -> None:
        """Everything of the profile taken apart, its data and cloud computer too."""
        ...

    def stop(self, name: str) -> None:
        """The profile's Atlas stopped and its cloud computer asleep, everything kept."""
        ...

    def start(self, name: str) -> None: ...

    def model_problem(self, name: str) -> ModelProblem | None:
        """What the profile's database says keeps its model from being called; None while it
        works. Raises when the database can't be read."""
        ...

    def model_spend(self, name: str, since: float) -> float:
        """What the profile's model calls since `since` cost, in dollars (its `usage` rows), read
        without writing; raises when its database can't be read."""
        ...

    def allowance_used_up(self, name: str) -> bool:
        """Whether the profile's config.yaml says its Model allowance is used up."""
        ...

    def set_allowance_used_up(self, name: str, *, used_up: bool) -> None:
        """The profile's config.yaml made to say so (or lifted), which it reads on every model
        call; raises when the step fails."""
        ...

    def root_disk(self) -> Disk:
        """How full the server's root filesystem is; raises when it can't be read."""
        ...


class Tell(Protocol):
    def email(self, to: str, letter: letters.Letter) -> None: ...

    def slack(self, text: str) -> None: ...


class Payments(rewards.Charges, Protocol):
    def refund(self, plan: Plan) -> None:
        """The Plan's latest payment refunded in full and its subscription cancelled now."""
        ...

    def cancel(self, plan: Plan) -> None:
        """The Plan's subscription cancelled now, with no refund."""
        ...


@dataclass
class Builder:
    accounts: Accounts
    hands: Hands
    tell: Tell
    payments: Payments
    most_reps: Callable[[], int]
    server_url: str
    now: Callable[[], float]
    free_week_model_usd: Callable[[], float] = field(default=lambda: FREE_WEEK_MODEL_USD)

    def run_due(self) -> bool:
        """The next due job run; whether there was one."""
        job = self.accounts.jobs.due()
        if job is None:
            return False
        account = self.accounts.account(job.account)
        if account is None:
            self.accounts.jobs.finish(job)
            return True
        if job.kind == "build":
            self._build(job, account)
        else:
            self._change(job, account)
        return True

    def sweep(self) -> None:
        """Jobs for every Account whose Plan has moved on; the warnings; the waiting list."""
        now = self.now()
        for account in self.accounts.every_account():
            plan = self.accounts.plans.of(account.id)
            self._sweep_one(account, plan, now, ok=good(plan, now))
        self._tell_guests(now)
        self._email_phone_pages()
        self._reward_inviters(now)
        guest_weeks.sweep(self.accounts, self.hands, self.tell.slack, now)
        self._mark_room()
        self._offer_room()
        self._mark_allowances()
        self._mark_model()
        self._mark_disk()

    def _sweep_one(self, account: Account, plan: Plan | None, now: float, *, ok: bool) -> None:
        jobs = self.accounts.jobs
        failed = plan.payment_failed_at if plan and plan.status == "past_due" else None
        if failed is not None and jobs.tell_once(f"payment-failed:{account.id}:{failed}"):
            self._slack(f"{_who(account)}'s renewal payment failed; Stripe is retrying it.")
        if jobs.pending(account.id) is not None:
            return
        if account.profile is None:
            # A build that failed for this Plan isn't tried again until the Plan starts anew.
            gave_up = jobs.last_failed_build(account.id)
            given_up = plan is not None and gave_up is not None and gave_up >= plan.started_at
            wants = ok and not given_up and account.id not in jobs.waiting()
            paid = plan is not None and plan.kind == "paid"
            if wants and not jobs.build_or_wait(account.id, self.most_reps(), paid=paid):
                self._slack(f"{_who(account)} is waiting: the server is full.")
            return
        if account.locked_at is None and not ok:
            jobs.queue(account.id, "lock")
        elif account.locked_at is not None and ok:
            jobs.queue(account.id, "unlock")
        elif account.locked_at is not None and account.keep_until is not None:
            if now >= account.keep_until:
                jobs.queue(account.id, "delete")
            elif (
                now >= account.keep_until - WARN_BEFORE
                and account.email
                and jobs.tell_once(f"deleting:{account.id}:{account.keep_until}")
            ):
                self._email(account.email, letters.deleting(account.keep_until, self.server_url))

    def _tell_guests(self, now: float) -> None:
        """Each invited guest is emailed where the Mac app is as they join, once more if their
        free week hasn't started `REMIND_AFTER` later and they have no Plan, and `ENDING_SOON`
        before it ends."""
        jobs, plans = self.accounts.jobs, self.accounts.plans
        for guest in self.accounts.invites.every_guest():
            account = self.accounts.account(guest.account)
            if account is None or not account.email:
                continue
            if jobs.tell_once(f"invited:{account.id}"):
                inviter = self.accounts.account(guest.inviter) if guest.inviter else None
                through = f"{_who(inviter)}'s" if inviter else "an"
                self._slack(f"{account.email} joined through {through} invite link.")
                if guest.started_at is None:
                    invited = letters.invited(
                        account.email, inviter.name if inviter else None, self.server_url
                    )
                    self._email(account.email, invited)
                continue
            plan = plans.of(account.id)
            if guest.started_at is None:
                # A guest who got a Plan some other way has nothing left to start.
                late = plan is None and now - guest.joined_at >= REMIND_AFTER
                if late and jobs.tell_once(f"invite-reminder:{account.id}"):
                    self._email(
                        account.email, letters.not_started_yet(account.email, self.server_url)
                    )
                continue
            if (
                plan is not None
                and plan.kind == "free"
                and plan.until is not None
                and good(plan, now)
                and plan.until - now <= ENDING_SOON
                and jobs.tell_once(f"week-ending:{account.id}:{plan.until}")
            ):
                self._email(account.email, letters.week_ending(plan.until, self.server_url))

    def _email_phone_pages(self) -> None:
        """Each ask for the invite's phone page by email, sent once. One that doesn't go is tried
        again at the next sweep, `PHONE_PAGE_TRIES` times in all, then dropped and told."""
        invites = self.accounts.invites
        for ask in invites.emails_asked():
            account = self.accounts.account(ask.account)
            if account is not None and account.email:
                code = invites.of(account.id).code
                phone_page = invite_pages.phone_page(self.server_url, code)
                if not self._email(account.email, letters.invite_on_phone(phone_page)):
                    if invites.email_failed(ask) < PHONE_PAGE_TRIES:
                        continue
                    self._slack(
                        f"Atlas couldn't email {account.email} their invite's phone page"
                        f" after {PHONE_PAGE_TRIES} tries."
                    )
            invites.emailed(ask)

    def _reward_inviters(self, now: float) -> None:
        """Each inviter's days for every guest whose week started, emailed as they're given; a
        failure logged, said to Slack once per guest, and tried at the next sweep, until Stripe
        has refused it `rewards.REFUSALS` times, said to Slack as given up."""
        earned, failed = rewards.settle(self.accounts, self.payments, now)
        for given in earned:
            guest = _who(given.guest) if given.guest else "a guest"
            if given.inviter.email:
                letter = letters.rewarded(guest, given.until, self.server_url, paid=given.paid)
                self._email(given.inviter.email, letter)
            what = "next charge on" if given.paid else "free until"
            self._slack(
                f"{_who(given.inviter)} gets 3 more days for inviting {guest}:"
                f" {what} {letters.date(given.until)}."
            )
        for stuck in failed:
            log.warning(
                "pushing back %s's charge for %s failed: %s",
                stuck.inviter.id,
                stuck.guest.account,
                stuck.error,
            )
            if stuck.gave_up:
                self._slack(
                    f"Gave up pushing back {_who(stuck.inviter)}'s next charge for an invited"
                    f" guest: Stripe refused it {rewards.REFUSALS} times ({stuck.error})."
                    " They get no days for that guest; their next guests go on."
                )
            elif self.accounts.jobs.tell_once(f"reward-failed:{stuck.guest.account}"):
                self._slack(
                    f"Pushing back {_who(stuck.inviter)}'s next charge for an invited guest"
                    f" failed ({stuck.error}); the builder tries again each minute."
                )

    def _mark_allowances(self) -> None:
        """Each running guest's Atlas held while their Free week's model spend is at or past the
        Model allowance, and lifted once it isn't, or their Plan is no longer that week (they
        paid); Esoteria's Slack hears once per guest's week and allowance. A profile that can't be
        read or written is left as it is until the next sweep
        (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md)."""
        jobs, allowance = self.accounts.jobs, self.free_week_model_usd()
        for guest in self.accounts.invites.every_guest():
            account = self.accounts.account(guest.account)
            profile = account.profile if account and account.locked_at is None else None
            if account is None or profile is None or guest.started_at is None:
                continue
            on_week = on_free_week(guest, self.accounts.plans.of(account.id))
            try:
                spent = self.hands.model_spend(profile, guest.started_at) if on_week else 0.0
                used_up = on_week and spent >= allowance
                if self.hands.allowance_used_up(profile) != used_up:
                    self.hands.set_allowance_used_up(profile, used_up=used_up)
            except Exception:  # tried again at the next sweep
                log.exception("holding %s at its Model allowance failed", profile)
                continue
            if used_up and jobs.tell_once(
                f"{ALLOWANCE_USED}{account.id}:{guest.started_at}:{allowance}"
            ):
                self._slack(
                    f"{_who(account)} used their free week's ${allowance:g} Model allowance"
                    f" (${spent:.2f} spent): their Atlas waits until they start a plan, or"
                    " free_week_model_usd is raised."
                )

    def _build(self, job: Job, account: Account) -> None:
        jobs, plan = self.accounts.jobs, self.accounts.plans.of(account.id)
        if account.profile is not None or not good(plan, self.now()):
            # Built already, or nothing to build for: refunded, ended, never paid.
            jobs.finish(job)
            return
        if job.profile is None:
            taken = jobs.names_taken() | {a.profile for a in self.accounts.every_account()}
            name = profile_name_for(
                account.email or account.id, lambda n: n in taken or self.hands.taken(n)
            )
            job = jobs.name(job, name)
        assert job.profile is not None
        try:
            if self.hands.taken(job.profile):
                self.hands.unmake(job.profile)  # an attempt cut short
            self.hands.make(job.profile)
        except Exception as failed:  # every failure is retried, then refunded
            log.exception("building %s for %s failed", job.profile, account.id)
            self._undo(job.profile)
            if job.attempts + 1 >= ATTEMPTS or self.now() - job.queued_at >= GIVE_UP_AFTER:
                self._give_up(job, account, plan, failed)
            else:
                jobs.retry(job, RETRY_AFTER[job.attempts], str(failed))
            return
        self.accounts.give_profile(account.id, job.profile)
        jobs.finish(job)
        jobs.leave_waiting(account.id)
        assert plan is not None
        if account.email:
            self._email(account.email, letters.ready(account.email, self.server_url))
        kind = "a paid plan" if plan.kind == "paid" else "a Free plan"
        self._slack(f"Atlas is ready for {_who(account)}, on {kind} ({job.profile}).")

    def _give_up(self, job: Job, account: Account, plan: Plan | None, failed: Exception) -> None:
        refunded = False
        if plan is not None and plan.kind == "paid":
            try:
                self.payments.refund(plan)
                self.accounts.plans.mark_refunded(account.id)
                refunded = True
            except Exception as refusing:  # said to Esoteria, never swallowed
                log.exception("refunding %s failed", account.id)
                self._slack(
                    f"Refunding {_who(account)} FAILED ({refusing}); refund them in Stripe's"
                    " dashboard."
                )
        self.accounts.jobs.fail(job, str(failed))
        if account.email:
            self._email(account.email, letters.not_set_up(self.server_url, refunded=refunded))
        paid = " Their payment was refunded." if refunded else ""
        self._slack(f"Setting up Atlas for {_who(account)} failed: {failed}.{paid}")

    def _change(self, job: Job, account: Account) -> None:
        """A lock, unlock or delete, retried at the last wait until it works."""
        jobs = self.accounts.jobs
        try:
            if self._apply_change(job.kind, account):
                return  # the job went with the Account
        except Exception as failed:  # tried again until it works
            log.exception("%s of %s failed", job.kind, account.id)
            if job.attempts + 1 == ATTEMPTS:
                self._slack(f"The {job.kind} of {_who(account)}'s Atlas keeps failing: {failed}")
            jobs.retry(job, RETRY_AFTER[min(job.attempts, ATTEMPTS - 1)], str(failed))
            return
        jobs.finish(job)

    def _apply_change(self, kind: str, account: Account) -> bool:
        """Run one lifecycle change if still needed; return True when the Account itself is gone."""
        profile = account.profile
        if kind == "forget":
            if profile is not None:
                self.hands.unmake(profile)
                self.accounts.forget_profile(profile)
            self.accounts.forget(account.id)
            self._slack(f"{_who(account)} deleted their account; it and its data are gone.")
            return True
        if profile is None:
            return False
        plan, now = self.accounts.plans.of(account.id), self.now()
        if kind == "lock":
            self._lock(account, profile, plan, now)
        elif kind == "unlock" and account.locked_at is not None and good(plan, now):
            self.hands.start(profile)
            self.accounts.unlock(account.id)
            self._slack(f"{_who(account)} is back: their Atlas is unlocked.")
        elif kind == "delete" and account.locked_at is not None and not good(plan, now):
            self.hands.unmake(profile)
            self.accounts.forget_profile(profile)
            self._slack(f"{_who(account)}'s Atlas and its data are deleted.")
        return False

    def _lock(self, account: Account, profile: str, plan: Plan | None, now: float) -> None:
        if account.locked_at is not None or good(plan, now):
            return
        if plan is not None and plan.kind == "paid" and plan.status in _CHARGEABLE:
            # Its grace ran out unpaid: Stripe charges it no more, nor alongside a restart.
            self.payments.cancel(plan)
        self.hands.stop(profile)
        self.accounts.lock(account.id, ended_at(plan, now) + KEPT_FOR)
        self._slack(f"{_who(account)}'s plan ended: their Atlas is locked.")

    def _mark_room(self) -> None:
        """Esoteria's Slack hears once each time the server crosses nearly full, and full; a
        server that goes straight to full hears only that."""
        jobs, most = self.accounts.jobs, self.most_reps()
        held = jobs.reps_held()
        full = held >= most
        for key, mark, said in (
            ("capacity:full", most, "is full: new users join the waiting list"),
            ("capacity:nearly-full", NEARLY_FULL * most, "is 80% full"),
        ):
            if held < mark:
                jobs.forget_told(key)
            elif jobs.tell_once(key) and (key == "capacity:full" or not full):
                self._slack(f"The server {said} ({held} of {most} users).")

    def _mark_model(self) -> None:
        """Esoteria's Slack hears once as a cause starts holding work in any running profile,
        however many profiles and runs it holds, and once when no running profile's work waits on
        it at two sweeps in a row: a held run trying again lets its profile's problem go until it
        fails again (`model_holds.try_again`), and one sweep may land in between. A sweep that
        couldn't read a profile ends nothing."""
        jobs = self.accounts.jobs
        holding: dict[str, list[ModelProblem]] = {}
        unsure = False
        for account in self.accounts.every_account():
            if account.profile is None or account.locked_at is not None:
                continue
            try:
                found = self.hands.model_problem(account.profile)
            except Exception:  # read again at the next sweep
                log.exception("reading %s's model problem failed", account.profile)
                unsure = True
                continue
            # A guest's used-up Model allowance is theirs, told by `_mark_allowances`.
            if found is not None and found.cause != model_holds.ALLOWANCE_USED_UP:
                holding.setdefault(found.cause, []).append(found)
        for cause, problems in holding.items():
            jobs.forget_told(MODEL_UNSEEN + cause)
            if jobs.tell_once(MODEL_PROBLEM + cause):
                runs = sum(problem.held for problem in problems)
                self._slack(
                    f"Atlas's model can't be called: {cause}. Work waits for it in"
                    f" {_count(len(problems), 'profile')} ({_count(runs, 'run')})."
                )
        if unsure:
            return
        for key, told_at in jobs.told(MODEL_PROBLEM).items():
            cause = key.removeprefix(MODEL_PROBLEM)
            if cause in holding or jobs.tell_once(MODEL_UNSEEN + cause):
                continue
            jobs.forget_told(key)
            jobs.forget_told(MODEL_UNSEEN + cause)
            self._slack(
                "Atlas's model can be called again, or no work waits for it any more:"
                f" {cause} (it began {_minutes(self.now() - told_at)} ago)."
            )

    def _mark_disk(self) -> None:
        """Esoteria's Slack hears as the server's disk goes over DISK_FULL used, again each DAY it
        stays over, and once when it is back under; a disk that can't be read changes nothing."""
        jobs = self.accounts.jobs
        try:
            disk = self.hands.root_disk()
        except Exception:  # read again at the next sweep
            log.exception("reading the server's disk failed")
            return
        now, began = self.now(), jobs.told(DISK_OVER).get(DISK_OVER)
        used, free = f"{disk.share_used:.0%}", f"{disk.free / GIB:.1f} GB free"
        if disk.share_used <= DISK_FULL:
            if began is not None:
                jobs.forget_told(DISK_OVER)
                jobs.forget_told(DISK_SAID)
                self._slack(
                    f"The server's disk is back under {DISK_FULL:.0%} full: {used} ({free});"
                    f" it was over for {_minutes(now - began)}."
                )
            return
        if began is None:
            jobs.tell_once(DISK_OVER)
            jobs.tell_once(DISK_SAID)
            self._slack(
                f"The server's disk is {used} full ({free}): past {DISK_FULL:.0%} the daily"
                " backups and a deploy's database copies are refused."
            )
            return
        said = jobs.told(DISK_SAID).get(DISK_SAID, began)
        if now - said >= DAY:
            jobs.forget_told(DISK_SAID)
            jobs.tell_once(DISK_SAID)
            self._slack(
                f"The server's disk is still {used} full ({free}), over {DISK_FULL:.0%}"
                f" for {_minutes(now - began)}."
            )

    def _offer_room(self) -> None:
        """The waiting list in order, one place each while there's room: a good Plan is built,
        anyone else emailed that there's room to start one."""
        jobs, plans = self.accounts.jobs, self.accounts.plans
        places = self.most_reps() - jobs.reps_held()
        for account_id in jobs.waiting():
            if places <= 0:
                return
            account = self.accounts.account(account_id)
            if account is None:
                jobs.leave_waiting(account_id)
                continue
            places -= 1
            if good(plans.of(account_id), self.now()):
                jobs.build_or_wait(account_id, self.most_reps())
            elif self.accounts.invites.start(account_id, self.most_reps()):
                # An invited guest who came to a full server: their free week starts with the room.
                continue
            else:
                # Nothing is built until they pay; their place is theirs to take.
                jobs.leave_waiting(account_id)
                if account.email:
                    self._email(account.email, letters.room(self.server_url))

    def _undo(self, profile: str) -> None:
        try:
            self.hands.unmake(profile)
        except Exception:  # the next attempt takes it apart first
            log.exception("taking apart %s after a failed build failed", profile)

    def _email(self, to: str, letter: letters.Letter) -> bool:
        """Whether it went."""
        try:
            self.tell.email(to, letter)
        except Exception:  # an email that didn't go never undoes the work
            log.exception("emailing %s %r failed", to, letter.subject)
            return False
        return True

    def _slack(self, text: str) -> None:
        try:
            self.tell.slack(text)
        except Exception:
            log.exception("telling Slack %r failed", text)


def _who(account: Account) -> str:
    return account.email or account.profile or account.id


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}" if number == 1 else f"{number} {thing}s"


def _minutes(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"
