export interface TextSegment {
  type: 'text';
  content: string;
}

export interface CitationSegment {
  type: 'citation';
  raw: string;
  evidenceIds: string[];
}

export type ParsedSegment = TextSegment | CitationSegment;

/**
 * Expand cross-bracket ranges like [E1]–[E3] or [E1]-[E3]
 */
function expandCrossBracketRanges(text: string): string {
  return text.replace(
    /\[\s*E(\d+)\s*\]\s*[-–—]\s*\[\s*E?(\d+)\s*\]/gi,
    (_match, startStr, endStr) => {
      const start = parseInt(startStr, 10);
      const end = parseInt(endStr, 10);
      if (Math.abs(end - start) > 50) return `[E${start}, E${end}]`;
      const step = end >= start ? 1 : -1;
      const ids: string[] = [];
      for (let i = start; step > 0 ? i <= end : i >= end; i += step) {
        ids.push(`E${i}`);
      }
      return `[${ids.join(', ')}]`;
    }
  );
}

/**
 * Parse an answer containing citation brackets like [E1], [E1, E2], [E1-E3]
 * into a sequential list of text chunks and citation chips.
 */
export function parseAnswerWithCitations(rawText: string): ParsedSegment[] {
  if (!rawText) return [];

  const textWithExpandedRanges = expandCrossBracketRanges(rawText);
  // Match brackets containing E followed by digits or ranges
  const citationBracketRegex = /\[([^\]]*\bE\d+\b[^\]]*)\]/gi;

  const segments: ParsedSegment[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = citationBracketRegex.exec(textWithExpandedRanges)) !== null) {
    const matchStart = match.index;
    const matchEnd = matchStart + match[0].length;
    const bracketContent = match[1];

    // Push preceding text segment if any
    if (matchStart > lastIndex) {
      segments.push({
        type: 'text',
        content: textWithExpandedRanges.slice(lastIndex, matchStart),
      });
    }

    // Parse IDs inside the bracket (e.g. "E1, E2" or "E1-E3")
    const evidenceIds: string[] = [];

    // Check for range patterns inside bracket: E1-E3 or E1–E3
    const innerRangeRegex = /\bE(\d+)\s*[-–—]\s*E?(\d+)\b/gi;
    let rangeMatch: RegExpExecArray | null;
    let cleanGroup = bracketContent;

    while ((rangeMatch = innerRangeRegex.exec(bracketContent)) !== null) {
      const start = parseInt(rangeMatch[1], 10);
      const end = parseInt(rangeMatch[2], 10);
      if (Math.abs(end - start) <= 50) {
        const step = end >= start ? 1 : -1;
        for (let i = start; step > 0 ? i <= end : i >= end; i += step) {
          evidenceIds.push(`E${i}`);
        }
      } else {
        evidenceIds.push(`E${start}`, `E${end}`);
      }
      cleanGroup = cleanGroup.replace(rangeMatch[0], ' ');
    }

    // Now extract individual IDs (e.g. E1, E2)
    const singleIdRegex = /\bE\d+\b/gi;
    let singleMatch: RegExpExecArray | null;
    while ((singleMatch = singleIdRegex.exec(cleanGroup)) !== null) {
      evidenceIds.push(singleMatch[0].toUpperCase());
    }

    // Deduplicate
    const uniqueIds = Array.from(new Set(evidenceIds.map((id) => id.toUpperCase())));

    if (uniqueIds.length > 0) {
      segments.push({
        type: 'citation',
        raw: match[0],
        evidenceIds: uniqueIds,
      });
    } else {
      // Fallback as normal text if no valid E# was found
      segments.push({
        type: 'text',
        content: match[0],
      });
    }

    lastIndex = matchEnd;
  }

  // Push remaining text
  if (lastIndex < textWithExpandedRanges.length) {
    segments.push({
      type: 'text',
      content: textWithExpandedRanges.slice(lastIndex),
    });
  }

  return segments;
}
