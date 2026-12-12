import { useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Plus, Users, History } from "lucide-react-native";
import type { ListTab } from "../../desktop/src/contract/generated";
import {
  Problem,
  Page,
  Label,
  Row,
  IconButton,
  Field,
  Card,
  Button,
} from "../src/ui";
import { Add } from "../src/records/Add";
import { tabs, nameOf, introduction } from "../src/records/model";
import {
  Chips,
  Results,
  compose,
  openRecord,
  usePages,
} from "../src/records/shared";

export default function People() {
  const { view, tab } = useLocalSearchParams<{
    view?: string;
    tab?: ListTab;
  }>();
  const [filter, pick] = useState<ListTab>(
    tab && Object.hasOwn(tabs, tab) ? tab : "all",
  );
  const [words, type] = useState("");
  const [reach, more] = useState(12);
  const read = usePages(filter, words, reach);
  const fill = read.first?.first_fill;
  if (view === "add")
    return <Add start={tab === "companies" ? "company" : "person"} />;
  if (view === "reach")
    return (
      <Page title="Within reach" back>
        <Label tone="secondary">
          Ask someone you know for an introduction.
        </Label>
        {read.isLoading && <ActivityIndicator />}
        <Problem error={read.error} retry={() => void read.refetch()} />
        {read.first && !read.first.within_reach_count && (
          <Label>No suggestions yet.</Label>
        )}
        {read.first?.within_reach.map(({ page, via }) => (
          <Card key={page.path}>
            <Row title={nameOf(page)} onPress={() => openRecord(page.path)} />
            {via.map((contact) => (
              <View key={contact.path} style={{ gap: 6 }}>
                <Row
                  title={"Via " + nameOf(contact)}
                  onPress={() => openRecord(contact.path)}
                />
                <Button
                  title="Ask for an intro"
                  primary
                  onPress={() => compose(introduction(page, contact))}
                />
              </View>
            ))}
          </Card>
        ))}
        {(read.first?.within_reach_count ?? 0) > reach && (
          <Button title="Show more" onPress={() => more(reach + 12)} />
        )}
      </Page>
    );
  return (
    <Page
      title="Rolodex"
      back
      right={
        <IconButton
          label="Add to Rolodex"
          icon={Plus}
          onPress={() =>
            router.push({
              pathname: "/people",
              params: { view: "add", tab: filter },
            })
          }
        />
      }
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
    >
      <Field
        accessibilityLabel="Search Rolodex"
        placeholder="Find a person, company or deal"
        value={words}
        autoCorrect={false}
        clearButtonMode="while-editing"
        onChangeText={type}
      />
      <Chips
        selected={filter}
        change={pick}
        items={(Object.keys(tabs) as ListTab[])
          .filter(
            (id) =>
              id === "all" ||
              id === filter ||
              read.first?.counts.some((row) => row.tab === id && row.count > 0),
          )
          .map((id) => ({
            id,
            label: id === "all" && words.trim() ? "All results" : tabs[id],
          }))}
      />
      {fill?.going_on && (
        <Label size={15}>
          Building your Rolodex
          {fill.people_left != null
            ? " · " + fill.people_left + " people left"
            : "…"}
        </Label>
      )}
      {fill?.stopped_by && (
        <Label tone="error">
          Reconnect {fill.stopped_by.app} to finish reading your contacts.
        </Label>
      )}
      <Results read={read} />
      {!!read.first?.within_reach_count && (
        <Row
          icon={Users}
          title="Within reach"
          detail={read.first.within_reach_count + " possible introductions"}
          onPress={() =>
            router.push({ pathname: "/people", params: { view: "reach" } })
          }
        />
      )}
      <Row
        title="Change history"
        icon={History}
        onPress={() =>
          router.push({ pathname: "/record", params: { view: "history" } })
        }
      />
    </Page>
  );
}
