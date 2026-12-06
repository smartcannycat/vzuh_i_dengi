const workspaceHashes = new Set([
  '#order',
  '#overview',
  '#sales',
  '#analytics',
  '#recommendations',
  '#reconciliation',
  '#registration',
])

export function entryLocation(href: string) {
  const url = new URL(href)
  if (
    url.pathname === '/' &&
    (url.searchParams.has('branch') ||
      url.searchParams.has('order') ||
      workspaceHashes.has(url.hash))
  ) {
    url.pathname = '/app'
  }
  return url
}
