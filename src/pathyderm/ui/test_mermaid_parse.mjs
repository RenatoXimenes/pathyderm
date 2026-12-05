import mermaid from 'mermaid';
try {
  const result = await mermaid.parse("graph TD\n A --", { suppressErrors: true });
  console.log("Parsed:", result);
} catch (e) {
  console.log("Error:", e.message);
}
