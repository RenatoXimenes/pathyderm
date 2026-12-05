import mermaid from 'mermaid';
const text = `graph TD\n A`;
try {
  const result = await mermaid.parse(text);
  console.log("Parsed:", result);
} catch (e) {
  console.log("Error:", e.message);
}
