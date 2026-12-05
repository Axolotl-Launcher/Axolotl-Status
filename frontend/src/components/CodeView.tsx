/** Monospace source view with line numbers. */
export function CodeView({ source }: { source: string }) {
  const lines = source.replace(/\n$/, '').split('\n')
  return (
    <pre className="code-block mono">
      {lines.map((line, index) => (
        <div key={index} className="code-line">
          <span className="ln">{index + 1}</span>
          <span>{line || ' '}</span>
        </div>
      ))}
    </pre>
  )
}

/** Unified diff with old/new line numbers kept from the hunk headers. */
export function DiffView({ diff }: { diff: string }) {
  if (!diff.trim()) return <div className="muted" style={{ fontSize: 13 }}>两个版本内容相同。</div>
  const rows = parseDiff(diff)
  return (
    <pre className="code-block mono">
      {rows.map((row) => (
        <div key={row.key} className={`code-line ${row.cls}`}>
          <span className="ln">{row.ln}</span>
          <span>{row.text || ' '}</span>
        </div>
      ))}
    </pre>
  )
}

interface DiffRow {
  key: number
  cls: string
  ln: string
  text: string
}

function parseDiff(diff: string): DiffRow[] {
  const rows: DiffRow[] = []
  let oldLine = 0
  let newLine = 0
  const lines = diff
    .replace(/\n$/, '')
    .split('\n')
    .filter((line) => !line.startsWith('---') && !line.startsWith('+++'))
  lines.forEach((line, index) => {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line)
    if (hunk) {
      oldLine = Number(hunk[1])
      newLine = Number(hunk[2])
      rows.push({ key: index, cls: 'hunk', ln: '', text: line })
    } else if (line.startsWith('+')) {
      rows.push({ key: index, cls: 'add', ln: String(newLine++), text: line })
    } else if (line.startsWith('-')) {
      rows.push({ key: index, cls: 'del', ln: String(oldLine++), text: line })
    } else {
      oldLine++
      rows.push({ key: index, cls: '', ln: String(newLine++), text: line })
    }
  })
  return rows
}
