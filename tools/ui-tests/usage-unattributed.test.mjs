// The spend with no phase (or task) is not a phase: drawn as a bar it sets the
// peak every real row is scaled to, and a ledger where it dominates draws the
// real rows at a fraction of a percent. uBars leaves it out of the bars and the
// scale and appends one note that states it - tokens, share of ALL spend, the
// main-loop / subagent split, the part dated before the plan's first task start,
// and the pointer to list it.
//
// The sandbox's element stub does not keep a tree, so `document.createElement`
// is replaced here by one that does; `el()` reads `document` at call time.
import vm from 'node:vm';
import { describe, expect, it } from 'vitest';
import { loadPanel, reach } from './sandbox.mjs';

function recordingElement(tag) {
  const e = {
    nodeType: 1, tag, className: '', kids: [], attrs: {}, style: {},
    append(...k) { this.kids.push(...k); },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    addEventListener() {},
  };
  return e;
}

function load(usage) {
  const { ctx } = loadPanel();
  ctx.document.createElement = recordingElement;
  ctx.document.createTextNode = (t) => ({ nodeType: 3, text: String(t) });
  vm.runInContext('USAGE = ' + JSON.stringify(usage) + ';', ctx);
  return { ctx, ...reach(ctx, ['uBars', 'F']) };
}

const walk = (n, out = []) => {
  out.push(n);
  (n.kids || []).forEach((k) => walk(k, out));
  return out;
};
const textOf = (n) => walk(n).filter((x) => x.nodeType === 3).map((x) => x.text).join('');
const widths = (nodes) => nodes.flatMap((n) => walk(n))
  .filter((x) => x.tag === 'i' && x.attrs.style).map((x) => x.attrs.style);
const notes = (nodes) => nodes.filter((n) => /unote/.test(n.className));

function fact(F, { phase, task, agent, tokens, ts, model }) {
  const row = [];
  row[F.ts] = ts || '2026-07-02T10';
  row[F.phase] = phase || '--';
  row[F.task] = task || '--';
  row[F.model] = model || 'opus';
  row[F.author] = 'me';
  row[F.agent] = agent || 'orchestrator';
  row[F.attr] = 'unattributed';
  row[F.tokens] = tokens;
  row[F.cost] = tokens * 0.001;
  row[F.msgs] = 1;
  return row;
}

describe('uBars: the unattributed bucket is stated, not drawn', () => {
  const build = (F) => [
    fact(F, { tokens: 400000, ts: '2026-06-20T10' }),            // main loop, before the plan
    fact(F, { tokens: 100000, agent: 'general-purpose' }),        // a subagent
    fact(F, { phase: 'P0', task: 'P0.1', tokens: 1000 }),
    fact(F, { phase: 'P1', task: 'P1.1', tokens: 500 }),
  ];

  it('draws the largest phase at full width and appends one note', () => {
    const { uBars, F } = load({ planStart: '2026-07-01', phaseTitles: {}, showCost: false });
    const out = uBars(build(F), 'phase', 'By phase');
    const w = widths(out);
    expect(w).toHaveLength(2);
    expect(w[0]).toMatch(/^width:100\.0%/);
    expect(w[1]).toMatch(/^width:50\.0%/);
    expect(textOf({ kids: out })).not.toMatch(/Uncategorized/);
    const n = notes(out);
    expect(n).toHaveLength(1);
    expect(out[out.length - 1]).toBe(n[0]);
    const t = textOf(n[0]);
    expect(t).toContain('500.0K tokens');
    expect(t).toContain('of all spend');
    expect(t).toContain('400.0K in the main loop, 100.0K in subagents');
    expect(t).toContain('400.0K of it is dated before 2026-07-01');
    expect(t).toContain('first-run backfill of older transcripts');
    expect(t).toContain('/audit:usage --attr unattributed');
  });

  it('names no backfill when the plan has no start or nothing predates it', () => {
    for (const planStart of [null, '2026-06-01']) {
      const { uBars, F } = load({ planStart, phaseTitles: {}, showCost: false });
      const t = textOf(notes(uBars(build(F), 'phase', 'By phase'))[0]);
      expect(t).not.toContain('backfill');
    }
  });

  it('leaves the task dimension the same way', () => {
    const { uBars, F } = load({ planStart: null, taskMeta: {}, showCost: false });
    const out = uBars(build(F), 'task', 'By task');
    expect(widths(out)[0]).toMatch(/^width:100\.0%/);
    expect(notes(out)).toHaveLength(1);
  });

  it('draws no bars and says so when everything is unattributed', () => {
    const { uBars, F } = load({ planStart: null, phaseTitles: {}, showCost: false });
    const out = uBars([fact(F, { tokens: 900 })], 'phase', 'By phase');
    expect(widths(out)).toHaveLength(0);
    expect(textOf(notes(out)[0])).toContain('No phase bars');
  });

  it('excludes nothing from a model list', () => {
    const { uBars, F } = load({ planStart: '2026-07-01', showCost: false });
    const out = uBars(build(F), 'model', 'By model');
    expect(notes(out)).toHaveLength(0);
    expect(widths(out)).toHaveLength(1);
  });
});
