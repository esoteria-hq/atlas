import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { useMutation } from "@tanstack/react-query";
import type {
  CreatableKind,
  Relationship,
} from "../../../desktop/src/contract/generated";
import { answerOf } from "../engine";
import { useAtlas } from "../runtime";
import { Button, Page, Label, Field, Row, Problem } from "../ui";
import { createFields, empty } from "./model";
import { Chips, compose, useRefresh } from "./shared";

export function Add({ start }: { start: CreatableKind }) {
  const { engine, online } = useAtlas();
  const [kind, pick] = useState<CreatableKind>(start);
  const [values, set] = useState(empty);
  const [relationship, choose] = useState<Relationship | "">("");
  const refresh = useRefresh();
  const add = useMutation({
    mutationFn: async () =>
      answerOf(
        await engine.once(
          "rolodex.create",
          createFields(kind, values, relationship || undefined),
        ),
      ),
    onSuccess: ({ path }) => {
      void refresh();
      router.replace({ pathname: "/record", params: { path } });
    },
    onError: () => void refresh(),
  });
  const person = kind === "person";
  const field = (
    id: keyof typeof empty,
    label: string,
    placeholder?: string,
  ) => (
    <View style={{ gap: 6 }}>
      <Label strong size={14}>
        {label}
      </Label>
      <Field
        accessibilityLabel={label}
        placeholder={placeholder}
        value={values[id]}
        editable={!add.isPending}
        autoCapitalize={
          id === "contact" || id === "website" ? "none" : "sentences"
        }
        autoCorrect={id === "notes"}
        multiline={id === "notes"}
        onChangeText={(value) => set({ ...values, [id]: value })}
      />
    </View>
  );
  const relationships = [
    "",
    "client",
    "prospect",
    "partner",
    "investor",
    "advisor",
    "vendor",
    "personal",
  ] as const;
  return (
    <Page
      title="Add to Rolodex"
      back
      footer={
        <>
          <Problem error={add.error} />
          <Button
            primary
            title={person ? "Add person" : "Add company"}
            disabled={!online || !values.name.trim()}
            busy={add.isPending}
            onPress={() => add.mutate()}
          />
        </>
      }
    >
      <Chips
        selected={kind}
        items={[
          { id: "person", label: "Person" },
          { id: "company", label: "Company" },
        ]}
        change={(value) => {
          if (kind !== value) {
            pick(value);
            set({ ...values, contact: "" });
            add.reset();
          }
        }}
      />
      {field("name", "Name")}
      {field(
        "contact",
        person ? "Email or phone" : "Domains",
        person ? "sam@example.com" : "example.com",
      )}
      {person ? field("title", "Title") : field("website", "Website")}
      {person ? field("company", "Company") : field("industry", "Industry")}
      <Label strong size={14}>
        Relationship
      </Label>
      <Chips
        selected={relationship}
        items={relationships.map((id) => ({
          id,
          label: id ? id.charAt(0).toUpperCase() + id.slice(1) : "Not sure yet",
        }))}
        change={choose}
      />
      {field("notes", "Notes")}
      <Row
        title="Ask Atlas to add someone"
        onPress={() =>
          compose(
            "Add this " +
              kind +
              " to my Rolodex: " +
              [values.name, values.contact, values.notes]
                .filter(Boolean)
                .join(", "),
          )
        }
      />
    </Page>
  );
}
