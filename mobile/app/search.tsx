import { useState } from "react";
import { router } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import { MessagesSquare, Users, Check, Search } from "lucide-react-native";
import { Field, Page, Label, Row, Section } from "../src/ui";
import {
  Entry,
  Load,
  useWords,
  useLibrary,
  DocumentEntry,
} from "../src/collections";
import { useAtlas } from "../src/runtime";
import { matches } from "../src/library";
import { useApprovals } from "../src/decisions";

export default function SearchPage() {
  const { engine, online } = useAtlas();
  const [input, set] = useState("");
  const query = useWords(input);
  const library = useLibrary();
  const docs = library.data
    ?.filter((d) => matches(query, d.title, d.preview, d.file_name, d.made_in))
    .slice(0, 8);
  const approvals = useApprovals();
  const cards = approvals.data?.waiting
    .filter((c) => matches(query, c.heading, c.summary, c.account))
    .slice(0, 6);
  const chats = useQuery({
    queryKey: ["chats", "lookup", query],
    enabled: online && !!query,
    queryFn: async () =>
      (await engine.request("session.search", { query, limit: 10 })).sessions,
  });
  const people = useQuery({
    queryKey: ["rolodex", "lookup", query],
    enabled: online && !!query,
    queryFn: async () =>
      (await engine.request("rolodex.pages", { words: query, limit: 10 }))
        .pages,
  });
  return (
    <Page back title="Search Atlas">
      <Field
        autoFocus
        value={input}
        onChangeText={set}
        placeholder="Chats, people, decisions and documents"
        clearButtonMode="while-editing"
        returnKeyType="search"
      />
      {!query ? (
        <>
          <Label tone="muted">Search across this Atlas.</Label>
          <Row
            icon={Search}
            title="Browse documents"
            onPress={() => router.push("/documents")}
          />
          <Row
            icon={Search}
            title="Browse activity"
            onPress={() => router.push("/activity")}
          />
        </>
      ) : (
        <>
          {[chats, people, approvals, library].map((read, i) => (
            <Load read={read} key={i} />
          ))}
          {chats.data &&
            people.data &&
            cards &&
            docs &&
            !chats.data.length &&
            !people.data.length &&
            !cards.length &&
            !docs.length && (
              <Label tone="muted">
                No matches. Try a name or shorter phrase.
              </Label>
            )}
          {!!cards?.length && (
            <Section title="Needs you">
              {cards.map((c) => (
                <Entry
                  key={c.id}
                  title={c.heading || c.summary || "Review request"}
                  detail={c.summary}
                  icon={Check}
                  onPress={() =>
                    router.push({ pathname: "/approval", params: { id: c.id } })
                  }
                />
              ))}
            </Section>
          )}
          {!!chats.data?.length && (
            <Section title="Chats">
              {chats.data.map((s) => (
                <Entry
                  key={s.id}
                  title={s.title || "Chat"}
                  detail={s.snippet.map((p) => p.text).join("") || s.preview}
                  icon={MessagesSquare}
                  onPress={() =>
                    router.push({ pathname: "/chat", params: { id: s.id } })
                  }
                />
              ))}
            </Section>
          )}
          {!!people.data?.length && (
            <Section title="People and companies">
              {people.data.map((s) => (
                <Entry
                  key={s.path}
                  title={s.name}
                  detail={s.title || s.company_name || s.kind}
                  icon={Users}
                  onPress={() =>
                    router.push({
                      pathname: "/record",
                      params: { path: s.path },
                    })
                  }
                />
              ))}
            </Section>
          )}
          {!!docs?.length && (
            <Section title="Documents">
              {docs.map((d) => (
                <DocumentEntry key={d.id} {...d} />
              ))}
            </Section>
          )}
        </>
      )}
    </Page>
  );
}
