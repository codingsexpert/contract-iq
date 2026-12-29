"use client";

import React from "react";

interface FormattedTextProps {
  text: string;
  className?: string;
}

const INLINE_PATTERN = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*|\[\d+\])/g;
const TABLE_SEP_RE = /^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$/;

function isTableRow(line: string): boolean {
  return line.includes("|") && line.replace(/\|/g, "").trim().length > 0;
}

function splitTableCells(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((c) => c.trim());
}

function parseAlignments(sepLine: string): ("left" | "center" | "right")[] {
  return splitTableCells(sepLine).map((cell) => {
    const c = cell.trim();
    if (c.startsWith(":") && c.endsWith(":")) return "center";
    if (c.endsWith(":")) return "right";
    return "left";
  });
}

function renderInline(line: string, keyPrefix: string): React.ReactNode[] {
  const parts = line.split(INLINE_PATTERN);
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={key}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={key} className="fmtCode">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={key}>{part.slice(1, -1)}</em>;
    }
    if (/^\[\d+\]$/.test(part)) {
      return (
        <span key={key} className="fmtCite">
          {part}
        </span>
      );
    }
    return <React.Fragment key={key}>{part}</React.Fragment>;
  });
}

function FormattedTextInner({ text, className }: FormattedTextProps) {
  const rawLines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];
  let listOrdered = false;

  const flushList = (keyIdx: number) => {
    if (listItems.length === 0) return;
    if (listOrdered) {
      blocks.push(
        <ol key={`ol-${keyIdx}`} className="fmtList">
          {listItems.map((item, idx) => (
            <li key={idx}>{renderInline(item, `ol-${keyIdx}-${idx}`)}</li>
          ))}
        </ol>,
      );
    } else {
      blocks.push(
        <ul key={`ul-${keyIdx}`} className="fmtList">
          {listItems.map((item, idx) => (
            <li key={idx}>{renderInline(item, `ul-${keyIdx}-${idx}`)}</li>
          ))}
        </ul>,
      );
    }
    listItems = [];
  };

  let idx = 0;
  while (idx < rawLines.length) {
    const line = rawLines[idx].trim();

    if (!line) {
      flushList(idx);
      idx += 1;
      continue;
    }

    // Parse GFM pipe tables: header line + separator line (e.g. | :--- | :---: |) + body rows
    const nextLine = idx + 1 < rawLines.length ? rawLines[idx + 1].trim() : "";
    if (isTableRow(line) && nextLine && TABLE_SEP_RE.test(nextLine)) {
      flushList(idx);
      const headers = splitTableCells(line);
      const aligns = parseAlignments(nextLine);
      idx += 2;
      const bodyRows: string[][] = [];
      while (idx < rawLines.length) {
        const rowLine = rawLines[idx].trim();
        if (!rowLine || !isTableRow(rowLine)) break;
        bodyRows.push(splitTableCells(rowLine));
        idx += 1;
      }
      const tblKey = idx;
      blocks.push(
        <div key={`tbl-${tblKey}`} className="fmtTableWrap">
          <table className="fmtTable">
            <thead>
              <tr>
                {headers.map((cell, ci) => (
                  <th key={ci} style={{ textAlign: aligns[ci] ?? "left" }}>
                    {renderInline(cell, `th-${tblKey}-${ci}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {bodyRows.map((cells, ri) => (
                <tr key={ri}>
                  {headers.map((_, ci) => (
                    <td key={ci} style={{ textAlign: aligns[ci] ?? "left" }}>
                      {renderInline(cells[ci] ?? "—", `td-${tblKey}-${ri}-${ci}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    if (/^(\*{3,}|-{3,}|_{3,})$/.test(line)) {
      flushList(idx);
      blocks.push(<hr key={`hr-${idx}`} className="fmtRule" />);
      idx += 1;
      continue;
    }
    const headingMatch = line.match(/^(#{1,4})\s+(.*)$/);
    if (headingMatch) {
      flushList(idx);
      blocks.push(
        <h4 key={`h-${idx}`} className="fmtHeading">
          {renderInline(headingMatch[2], `h-${idx}`)}
        </h4>,
      );
      idx += 1;
      continue;
    }
    const bulletMatch = line.match(/^[-*•]\s+(.*)$/);
    if (bulletMatch) {
      if (listItems.length > 0 && listOrdered) flushList(idx);
      listOrdered = false;
      listItems.push(bulletMatch[1]);
      idx += 1;
      continue;
    }
    const numMatch = line.match(/^\d+\.\s+(.*)$/);
    if (numMatch) {
      if (listItems.length > 0 && !listOrdered) flushList(idx);
      listOrdered = true;
      listItems.push(numMatch[1]);
      idx += 1;
      continue;
    }
    flushList(idx);
    blocks.push(
      <p key={`p-${idx}`} className="fmtPara">
        {renderInline(line, `p-${idx}`)}
      </p>,
    );
    idx += 1;
  }

  flushList(rawLines.length);

  return <div className={className ? `fmtRoot ${className}` : "fmtRoot"}>{blocks}</div>;
}

const FormattedText = React.memo(FormattedTextInner);
export default FormattedText;
