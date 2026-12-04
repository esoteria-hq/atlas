// Settings as other pages use it: its tabs, the repositories a connection reads, what a failed
// settings save says (the morning brief's keys on Routines), and Model's key form and the engine's
// words with their commands set as code, and which provider is the user's own model server (a
// first launch's Which AI).
export { GitHubRepositories } from "./GitHubRepositories";
export { Commands, isModelServer, KeyForm } from "./ModelTab";
export { notSaved, type SettingsTab, TABS } from "./settings-parts";
