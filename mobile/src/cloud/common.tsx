import { ActivityIndicator } from "react-native";
import { router } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, Label, Page, Problem } from "../ui";

export function day(seconds: number) {
  return new Date(seconds * 1000).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function SelfHosted({
  title,
  detail,
}: {
  title: string;
  detail: string;
}) {
  return (
    <Page back title={title}>
      <Card>
        <Label strong size={20}>
          Self-hosted Atlas
        </Label>
        <Label>{detail}</Label>
      </Card>
      <Button title="Your devices" onPress={() => router.push("/devices")} />
    </Page>
  );
}

export function useAccountView<T>(key: string, queryFn: () => Promise<T>) {
  const result = useQuery({
    queryKey: ["account", key],
    queryFn,
    staleTime: 0,
  });
  const refresh = () => void result.refetch();
  const status = (
    <>
      {result.isLoading && <ActivityIndicator />}
      {result.isPaused && !result.data && (
        <Label>Connect to the internet to check your account.</Label>
      )}
      <Problem error={result.error} retry={refresh} />
    </>
  );
  return { data: result.data, refresh, status };
}
