"""Client-facing web and DOCX renditions of a fixed commercial proposal (Phase 232).

**It renders; it never composes.** The input is a proposal version's *stored* canonical content
(``peak.proposal.canonical_json.v2``, Phase 231). :func:`client_blocks` turns it into one ordered
list of presentation blocks, and both renditions are written from that same list, so the web page
and the DOCX carry the same words in the same order (:func:`rendition_text` reads either back).

What the client sees, in this order: the title and who it is for; the engagement objective and North
Star; the business context; each proposed piece of work (its framing as recorded, and the related
recommendation in its own words); the scope of services with deliverables, exclusions, assumptions
and client dependencies; the fees and payment terms; and the important information.

**Business content is never reworded.** Every consultant-written and recorded sentence appears as
stored. Amounts are the stored exact decimal text, grouped by thousands with a dollar sign through
``Decimal`` formatting (no float). The fixed-fee and hourly fee statements, including "an estimate,
not a fixed fee and not a maximum", are carried word for word.

**Internal material is left out:**

- every identifier (proposal, client, engagement, consultant, roadmap item, recommendation revision,
  observation), the content provenance map, origin and template labels, and approval history;
- the internal-draft label;
- the two statements that describe Peak's internal records. :data:`CLIENT_STATEMENTS` maps each
  fixed statement to its client wording, or ``None`` to leave it out; nothing else is reworded.

Standard library only; deterministic bytes, so the same version always renders identically. The
DOCX reuses the Phase 209 WordprocessingML parts (styles, numbering, package parts) unchanged.
"""

from __future__ import annotations

import io
import re
import zipfile
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from peak.workspace.proposals import (
    DELIVERY_STATUS_LABEL,
    NO_TERMS_STATEMENT,
    PRICED_TERMS_STATEMENT,
    STATEMENTS,
)

from . import final_report_docx as _docx
from . import final_report_html as _html

HTML_MEDIA_TYPE = _html.HTML_MEDIA_TYPE
DOCX_MEDIA_TYPE = _docx.DOCX_MEDIA_TYPE

#: The fixed statements, in client wording. ``None`` leaves a statement out. Statements not listed
#: here (none exist today) would be shown as stored.
CLIENT_STATEMENTS: Dict[str, Optional[str]] = {
    STATEMENTS[0]: STATEMENTS[0],  # advisory work, not audit or assurance: shown as stored
    STATEMENTS[1]: STATEMENTS[1],  # expected outcomes are not guaranteed results: as stored
    PRICED_TERMS_STATEMENT: (
        "The fees and payment terms in this proposal are stated in US dollars. This proposal is "
        "not an agreement, and its delivery does not authorize any work."),
    NO_TERMS_STATEMENT: None,  # an unpriced proposal is never delivered
    STATEMENTS[3]: None,  # about Peak's internal roadmap and engagement phases
    STATEMENTS[4]: None,  # about which parts are quoted from Peak's internal records
}

#: Peak-owned internal sentences that must never appear in a client rendition. Exact sentences
#: only, as for the Final Report: business text is never searched for ordinary words.
INTERNAL_MARKERS = (DELIVERY_STATUS_LABEL, PRICED_TERMS_STATEMENT, STATEMENTS[3], STATEMENTS[4],
                    NO_TERMS_STATEMENT)

Block = Tuple[str, object]


def usd(amount: str) -> str:
    """``"6984.38"`` → ``"$6,984.38"``. Exact: formats the stored decimal text with ``Decimal``."""
    return f"${Decimal(amount):,.2f}"


def _pairs(rows) -> List[Block]:
    shown = [(label, value) for label, value in rows if value]
    return [("table", shown)] if shown else []


def _list(label: str, items) -> List[Block]:
    items = [i for i in (items or []) if i]
    return [("h3", label), ("bullets", items)] if items else []


def _fees(t: dict) -> List[Block]:
    if t.get("pricing_method") == "fixed_fee":
        rows = [("Pricing", "Fixed fee"), ("Fixed fee (total)", usd(t["fixed_fee"]))]
    else:
        rows = [("Pricing", "Hourly"), ("Hourly rate", f"{usd(t['hourly_rate'])} per hour"),
                ("Estimated hours", t["estimated_hours"]),
                ("Estimated total fees", f"{usd(t['estimated_total_fees'])} (estimate, not a maximum)")]
    rows.append(("Currency", t["currency"]))
    out: List[Block] = [("h1", "Fees and payment terms"), ("table", rows),
                        ("notice", t["fee_statement"])]
    out += _list("Payment schedule", t.get("payment_schedule"))
    if t.get("payment_terms"):
        out += [("h3", "Payment terms"), ("p", t["payment_terms"])]
    return out


def client_blocks(content: dict) -> List[Block]:
    """The client document as ordered blocks, from stored v2 proposal content. Pure."""
    client = content.get("client") or {}
    engagement = content.get("engagement") or {}
    prepared = content.get("prepared_by") or {}
    ctx = content.get("business_context") or {}
    scope = content.get("proposed_scope") or {}
    subtitle = " · ".join(p for p in (
        f"Proposal for {client['organization_label']}" if client.get("organization_label") else
        "Proposal", f"Prepared by {prepared['name']}" if prepared.get("name") else None) if p)
    out: List[Block] = [("title", content["title"]), ("subtitle", subtitle)]

    context = _pairs([("Engagement objective", engagement.get("objective")),
                      ("North Star", engagement.get("north_star")),
                      ("Business objectives", ctx.get("business_objectives")),
                      ("Problem or opportunity", ctx.get("problem_or_opportunity")),
                      ("Why this work is proposed", ctx.get("rationale"))])
    if context:
        out += [("h1", "Context")] + context

    out.append(("h1", "Proposed work"))
    for work in content.get("selected_work") or []:
        out.append(("h2", work["title"]))
        out += _pairs([("Issue or opportunity", work.get("problem_framing")),
                       ("Why it matters", work.get("rationale")),
                       ("Expected outcome", work.get("expected_outcome")),
                       ("Related recommendation",
                        (work.get("source_recommendation") or {}).get("recommendation_text"))])

    out.append(("h1", "Scope of services"))
    out.append(("p", scope.get("scope_of_services") or ""))
    if scope.get("expected_outcomes"):
        out += [("h3", "Expected outcomes (not guaranteed results)"),
                ("p", scope["expected_outcomes"])]
    out += _list("Deliverables", scope.get("deliverables"))
    out += _list("Exclusions and limitations", scope.get("exclusions"))
    out += _list("Assumptions", scope.get("assumptions"))
    out += _list("Client dependencies", scope.get("client_dependencies"))

    out += _fees(content["commercial_terms"])

    statements = [CLIENT_STATEMENTS.get(s, s) for s in content.get("statements") or []]
    statements = [s for s in statements if s]
    if statements:
        out += [("h1", "Important information")] + [("p", s) for s in statements]
    return out


def _footer(content: dict, training: bool = False) -> str:
    org = (content.get("client") or {}).get("organization_label")
    text = " · ".join(p for p in (content["title"], org) if p)
    if training:  # Phase 237 (AL55)
        from .release_presentation import TRAINING_LABEL

        return f"{TRAINING_LABEL} · {text}"
    return text


# --------------------------------------------------------------------------- web


def render_html(content: dict, training: bool = False) -> bytes:
    """One static HTML document (UTF-8). No script, no external resource. ``training`` (Phase 237)
    adds the training banner and footer label; with it false every byte is unchanged."""
    e, p = _html._e, _html._p
    body: List[str] = [_html.training_banner_html()] if training else []
    for kind, value in client_blocks(content):
        if kind == "title":
            body.append(f"<h1>{e(value)}</h1>")
        elif kind == "subtitle":
            body.append(p(value, "subtitle"))
        elif kind == "h1":
            body.append(f"<h2>{e(value)}</h2>")
        elif kind == "h2":
            body.append(f"<h3>{e(value)}</h3>")
        elif kind == "h3":
            body.append(f"<h4>{e(value)}</h4>")
        elif kind == "p":
            body.append(p(value))
        elif kind == "notice":
            body.append(p(value, "notice"))
        elif kind == "bullets":
            body += _html._bullets(value)
        elif kind == "table":
            body.append(_html._table(value))
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{e(content['title'])}</title><style>{_html._STYLE}</style></head>"
            f"<body><main>{''.join(body)}<footer>{e(_footer(content, training))}</footer></main>"
            "</body></html>")
    return page.encode("utf-8")


# --------------------------------------------------------------------------- DOCX

_DOCX_STYLE = {"title": "Title", "subtitle": "Subtitle", "h1": "Heading1", "h2": "Heading2",
               "h3": "Heading3", "p": None, "notice": "Notice"}


def render_docx(content: dict, training: bool = False) -> bytes:
    """An editable Word document with the same blocks as :func:`render_html`. Deterministic."""
    body: List[str] = [_docx.training_banner_docx()] if training else []
    for kind, value in client_blocks(content):
        if kind == "bullets":
            body += _docx._bullets(value)
        elif kind == "table":
            body.append(_docx._table(value))
        else:
            body.append(_docx._p(value, _DOCX_STYLE[kind]))
    sect = ('<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter"/>'
            '<w:pgSz w:w="12240" w:h="15840"/>'
            '<w:pgMar w:top="1440" w:right="1260" w:bottom="1440" w:left="1260" '
            'w:header="720" w:footer="600" w:gutter="0"/></w:sectPr>')
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<w:document {_docx._W} {_docx._R}><w:body>{"".join(body)}{sect}</w:body>'
                f'</w:document>')
    parts = (("[Content_Types].xml", _docx._CONTENT_TYPES_XML),
             ("_rels/.rels", _docx._PACKAGE_RELS_XML),
             ("word/_rels/document.xml.rels", _docx._DOCUMENT_RELS_XML),
             ("word/document.xml", document),
             ("word/styles.xml", _docx._STYLES_XML),
             ("word/numbering.xml", _docx._NUMBERING_XML),
             ("word/footer1.xml", _docx._footer_xml(_footer(content, training))))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, xml in parts:
            info = zipfile.ZipInfo(name, date_time=_docx._ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, xml.encode("utf-8"))
    return buffer.getvalue()


def docx_file_name(content: dict) -> str:
    """An ASCII-safe attachment name from the client and title, e.g. ``proposal-acme-pilot.docx``."""
    def slug(value):
        return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")[:60]

    parts = [p for p in (slug((content.get("client") or {}).get("organization_label")),
                         slug(content.get("title"))) if p]
    return "-".join(["proposal", *parts]) + ".docx"


def renditions(content: dict, training: bool = False) -> dict:
    """``{type: (media_type, file_name, renderer, bytes)}``, as Phase 213 stores them.

    ``training`` (Phase 237, AL55) is true only for an internal test engagement's proposal."""
    name = docx_file_name(content)
    return {"web": (HTML_MEDIA_TYPE, None, __name__, render_html(content, training)),
            "docx": (DOCX_MEDIA_TYPE, f"internal-test-{name}" if training else name, __name__,
                     render_docx(content, training))}


def internal_marker_problems(rendered: Dict[str, bytes]) -> List[str]:
    """Peak-owned internal text found in the stored renditions; empty when there is none."""
    from .release_presentation import rendition_text

    problems = []
    for kind in sorted(rendered):
        text = rendition_text(kind, rendered[kind])
        for marker in INTERNAL_MARKERS:
            if " ".join(marker.split()) in text:
                problems.append(f"{kind}: contains internal text “{marker[:48]}…”")
    return problems
