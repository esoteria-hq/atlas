const path = require("node:path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
const desktop = path.resolve(__dirname, "../desktop");
config.watchFolders = [...config.watchFolders, desktop];
config.resolver.nodeModulesPaths = [path.join(__dirname, "node_modules")];
config.resolver.disableHierarchicalLookup = true;
module.exports = config;

const fonts = process.env.ATLAS_SATOSHI_FONTS_DIR?.trim();
if (fonts) {
  const dir = path.resolve(fonts);
  config.watchFolders.push(dir);
  const resolve = config.resolver.resolveRequest;
  config.resolver.resolveRequest = (context, name, platform) => {
    const weight = /\/hanken-grotesk-(400|500|700)\.woff2$/.exec(name)?.[1];
    return (resolve ?? context.resolveRequest)(
      context,
      weight ? path.join(dir, "satoshi-" + weight + ".woff2") : name,
      platform,
    );
  };
}
