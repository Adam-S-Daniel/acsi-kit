const { defineConfig } = require("@playwright/test");

module.exports = defineConfig({
  testDir: "./e2e",
  webServer: { command: "node src/server.js", port: 3000 },
});
