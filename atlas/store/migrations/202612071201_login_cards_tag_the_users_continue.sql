-- A Continue pressed before `continued_at` was kept is known only by the direction it gave the
-- card's sign-in work, word for word.
UPDATE login_cards
SET continued_at = (
    SELECT max(created_at) FROM task_authority
    WHERE task_id = login_cards.task_id
      AND instruction = 'The user pressed Continue on the login card and is there to sign in.'
)
WHERE continued_at IS NULL;
