"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {createRequire} = require("node:module");
const sharp = createRequire("/opt/hxydhjxc/package.json")("sharp");
sharp.cache(false);
sharp.concurrency(1);
const root = fs.realpathSync("/opt/hxydhjxc/public/uploads/products");
async function main() {
  const inputs = JSON.parse(fs.readFileSync(0, "utf8"));
  const output = Object.create(null);
  for (const [code, name] of Object.entries(inputs)) {
    if (!/^[A-Za-z0-9_-]+\.(?:jpe?g|webp|png)$/i.test(name)) continue;
    try {
      const file = fs.realpathSync(path.join(root,name));
      if (path.dirname(file) !== root || fs.statSync(file).size > 20 * 1024 * 1024) continue;
      const bytes = await sharp(file,{limitInputPixels: 32000000}).rotate()
        .resize({width:160,height:160,fit:"inside",withoutEnlargement:true}).webp({quality:72}).toBuffer();
      if (bytes.byteLength<=32000) output[code]="data:image/webp;base64,"+bytes.toString("base64");
    } catch { /* A missing product image can use the normal catalogue placeholder. */ }
  }
  process.stdout.write(JSON.stringify(output));
}
main().catch(() => {process.exitCode = 1;});
