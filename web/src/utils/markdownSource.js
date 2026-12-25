export function buildMarkdownUrl(basePath, filename, cacheBuster) {
  const normalizedBasePath = basePath.replace(/\/+$/, '');
  const normalizedFilename = filename.replace(/^\/+/, '');
  return `${normalizedBasePath}/${normalizedFilename}?t=${cacheBuster}`;
}

// Older weekly RSS entries sometimes quote the headline and publisher again.
// Omit only those captions from the reader, leaving the download intact.
export function compactDigest(markdown) {
  return markdown.split('\n').filter((line, i, lines) => {
    if (!line.startsWith('  > ') || !lines[i - 1]?.startsWith('- **')) return true;
    const caption = line.slice(4).trim().replace(/(?:&nbsp;){2}/g, ' - ');
    return !lines[i - 1].trimEnd().endsWith('**' + caption + '**');
  }).join('\n');
}
