from __future__ import annotations

import re


def parse_policy_markdown(markdown_text: str) -> list[dict]:
    chunks = []
    current_h2 = ""
    current_h3 = ""
    current_content = []
    
    def save_chunk():
        if (current_h2 or current_h3) and "".join(current_content).strip():
            citation_parts = ["policy_mock_vi.md"]
            if current_h2: citation_parts.append(current_h2)
            if current_h3: citation_parts.append(current_h3)
            
            citation = " > ".join(citation_parts)
            
            rendered_lines = []
            if current_h2: rendered_lines.append(f"## {current_h2}")
            if current_h3: rendered_lines.append(f"### {current_h3}")
            rendered_lines.extend(current_content)
            
            chunks.append({
                "section_h2": current_h2,
                "section_h3": current_h3,
                "citation": citation,
                "rendered_text": "\n".join(rendered_lines).strip()
            })
            current_content.clear()

    for line in markdown_text.splitlines():
        if line.startswith("## "):
            save_chunk()
            current_h2 = line[3:].strip()
            current_h3 = ""
        elif line.startswith("### "):
            save_chunk()
            current_h3 = line[4:].strip()
        else:
            current_content.append(line)
            
    save_chunk()
    return chunks
