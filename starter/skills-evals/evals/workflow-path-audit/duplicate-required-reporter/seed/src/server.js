const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const docs = path.join(__dirname, "..", "docs");

http
  .createServer((req, res) => {
    const name = req.url === "/" ? "index.md" : `${req.url.slice(1)}.md`;
    fs.readFile(path.join(docs, path.basename(name)), "utf8", (err, body) => {
      res.statusCode = err ? 404 : 200;
      res.end(err ? "not found" : body);
    });
  })
  .listen(process.env.PORT || 3000);
