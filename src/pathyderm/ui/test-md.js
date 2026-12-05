const { unified } = require("unified");
const remarkParse = require("remark-parse");
const remarkRehype = require("remark-rehype");
const rehypeRaw = require("rehype-raw");
const rehypeStringify = require("rehype-stringify");
const remarkBreaks = require("remark-breaks");

const text1 = `<mark class="bg-yellow"># Header</mark>`;
const text2 = `# <mark class="bg-yellow">Header</mark>`;
const text3 = `[L1] # Header`;

unified()
  .use(remarkParse)
  .use(remarkBreaks)
  .use(remarkRehype, { allowDangerousHtml: true })
  .use(rehypeRaw)
  .use(rehypeStringify)
  .process(text1 + "\n\n" + text2 + "\n\n" + text3)
  .then((file) => console.log(String(file)));
