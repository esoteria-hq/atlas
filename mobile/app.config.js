const fs = require("node:fs");
const path = require("node:path");

module.exports = ({ config }) => {
  const logo = (tone) =>
    fs.readFileSync(
      path.resolve(
        __dirname,
        "../desktop/src/renderer/assets/brand/lockup-small-" + tone + ".svg",
      ),
      "utf8",
    );
  return {
    ...config,
    extra: { lightLogo: logo("light"), darkLogo: logo("dark") },
  };
};
