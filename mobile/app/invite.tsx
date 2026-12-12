import { useMemo } from "react";
import { Share, View } from "react-native";
import { useMutation } from "@tanstack/react-query";
import { Share2 } from "lucide-react-native";
import Svg, { Path, Rect } from "react-native-svg";
import { encode } from "uqr";
import { useAtlas } from "../src/runtime";
import { Button, Card, Label, Page, Problem, Row, Section } from "../src/ui";
import { account } from "../src/cloud/account";
import { day, SelfHosted, useAccountView } from "../src/cloud/common";

export default function Invite() {
  return useAtlas().profile.kind === "cloud" ? (
    <CloudInvite />
  ) : (
    <SelfHosted
      title="Invite"
      detail="Invites give someone their own Atlas Cloud account. To use this Atlas on another phone, connect it from your computer."
    />
  );
}

function GuestCode({ link }: { link: string }) {
  const { size, path } = useMemo(() => {
    const code = encode(link, { ecc: "M", border: 4 });
    return {
      size: code.size,
      path: code.data
        .flatMap((row, y) =>
          row.flatMap((on, x) => (on ? [`M${x} ${y}h1v1h-1z`] : [])),
        )
        .join(""),
    };
  }, [link]);
  return (
    <View
      style={{ alignSelf: "center" }}
      accessible
      accessibilityRole="image"
      accessibilityLabel="Scan to open the invite link"
    >
      <Svg width={size * 5} height={size * 5} viewBox={`0 0 ${size} ${size}`}>
        <Rect width={size} height={size} fill="white" />
        <Path d={path} fill="black" />
      </Svg>
    </View>
  );
}

function CloudInvite() {
  const api = account(useAtlas().profile);
  const { data, refresh, status } = useAccountView("invite", api.invite);
  const send = useMutation({ mutationFn: api.email });
  const share = useMutation({
    mutationFn: (link: string) =>
      Share.share({ message: "Try Atlas for a week.", url: link }),
  });
  return (
    <Page back title="Invite" refresh={refresh}>
      {status}
      {data === null && (
        <Label>Invites aren’t available for this account.</Label>
      )}
      {!!data && (
        <>
          <Label strong size={23}>
            {data.places_left === 0
              ? "All places taken"
              : "Give a week of Atlas"}
          </Label>
          <Label tone="secondary">
            {data.places_left} of {data.places} places left. Each friend gets
            their own Atlas. Your chats and connections stay private.
          </Label>
          {data.places_left > 0 && (
            <Card>
              <GuestCode link={data.link} />
              <Label
                selectable
                size={14}
                tone="muted"
                style={{ textAlign: "center" }}
              >
                {data.link}
              </Label>
              <Button
                primary
                icon={Share2}
                title="Share invite link"
                busy={share.isPending}
                onPress={() => share.mutate(data.link)}
              />
              {send.isSuccess ? (
                <Label accessibilityRole="alert">
                  Check your inbox shortly for your invite page.
                </Label>
              ) : (
                <Button
                  title="Email me my invite page"
                  busy={send.isPending}
                  onPress={() => send.mutate()}
                />
              )}
              <Problem error={share.error || send.error} />
            </Card>
          )}
          {data.guests.length > 0 && (
            <Section title="Joined through your link">
              <Card>
                {data.guests.map((g, i) => (
                  <Row
                    key={i}
                    title={g.name || g.email || "Guest"}
                    detail={
                      g.started_at
                        ? "Free week started " + day(g.started_at)
                        : "Joined " + day(g.joined_at)
                    }
                  />
                ))}
              </Card>
            </Section>
          )}
        </>
      )}
    </Page>
  );
}
