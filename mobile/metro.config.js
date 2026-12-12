const path = require("node:path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
const desktop = path.resolve(__dirname, "../desktop");
config.watchFolders = [...config.watchFolders, desktop];
config.resolver.nodeModulesPaths = [path.join(__dirname, "node_modules")];
config.resolver.disableHierarchicalLookup = true;
module.exports = config;
