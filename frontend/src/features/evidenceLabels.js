// Keep the same file reference in the picker and review, even after sorting.
export function evidenceLabels(documents) {
  const names = new Set();
  const duplicates = new Set();
  for (const { original_filename: name } of documents) {
    if (names.has(name)) duplicates.add(name);
    names.add(name);
  }
  return new Map(
    documents.map(({ id, original_filename: name }) => [
      id,
      duplicates.has(name) ? `${name} · ref ${id.slice(0, 8)}` : name,
    ]),
  );
}
