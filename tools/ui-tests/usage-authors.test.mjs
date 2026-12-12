// The By author bars, the person header and the hour-by-day views over facts that
// come from two places: the ledger (metered per turn) and the journal (one total
// per session and model, ONE timestamp, no per-turn split). The author list must
// reach a journal-only author, every place that shows a person's figure must say
// where it was read from - and how much from each when both - and the hour views
// must not draw a fact that never had an hour.
//
// The sandbox's element stub does not keep a tree, so `document.createElement`
// is replaced by one that does and records listeners; `tipShow` is replaced to
// capture what a tooltip would have been built from.
import vm from 'node:vm';
import { describe, expect, it } from 'vitest';
import { loadPanel, reach } from './sandbox.mjs';

function recordingElement(tag) {
  return {
    nodeType: 1, tag, className: '', kids: [], attrs: {}, style: {}, handlers: {},
    append(...k) { this.kids.push(...k); },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    addEventListener(type, fn) { this.handlers[type] = fn; },
  };
}

const WORDS = {
  ledger: 'the usage ledger: metered per turn',
  journal: 'the journal rows: one total per session and model, no per-turn split',
};

function load(usage, filters) {
  const { ctx } = loadPanel();
  ctx.document.createElement = recordingElement;
  ctx.document.createTextNode = (t) => ({ nodeType: 3, text: String(t) });
  const shown = { tip: null };
  ctx.tipShow = (e, nodes) => { shown.tip = nodes; };
  vm.runInContext('USAGE = ' + JSON.stringify(usage) + ';', ctx);
  const got = reach(ctx, ['uBasisNote', 'uBars', 'uPersonBasis', 'uHourFacts', 'uHourNote', 'uBasisSplit',
    'uBasisShort', 'UF', 'F']);
  Object.assign(got.UF, filters || {});
  return { ctx, shown, ...got };
}

const walk = (n, out = []) => {
  out.push(n);
  (n.kids || []).forEach((k) => walk(k, out));
  return out;
};
const textOf = (n) => walk(n).filter((x) => x.nodeType === 3).map((x) => x.text).join('');
const rows = (nodes) => nodes.filter((n) => /\burow\b/.test(n.className));

function fact(F, { author, tokens, basis, ts }) {
  const row = [];
  row[F.ts] = ts || '2026-12-02T10';
  row[F.phase] = '--';
  row[F.task] = '--';
  row[F.model] = 'opus';
  row[F.author] = author;
  row[F.agent] = basis === 'journal' ? 'session' : 'orchestrator';
  row[F.attr] = 'unattributed';
  row[F.tokens] = tokens;
  row[F.cost] = tokens * 0.001;
  row[F.msgs] = 1;
  row[F.unpriced] = 0;
  row[F.basis] = basis;
  return row;
}

const payload = { showCost: false, rolled: false, planStart: null, phaseTitles: {},
  factBasis: { words: WORDS, sessions: '1 session(s) from the ledger, 1 from the journal',
    readError: null } };

describe('a journal-based author is reached, and labelled with its basis', () => {
  it('the By author bars include the journal-only author', () => {
    const { uBars, F } = load(payload);
    const facts = [fact(F, { author: 'a@x.io', tokens: 3000, basis: 'ledger' }),
      fact(F, { author: 'b@x.io', tokens: 1000, basis: 'journal', ts: '2026-12-02T17' })];
    const out = uBars(facts, 'author', 'By author');
    const names = rows(out).map((r) => textOf(r));
    expect(names).toHaveLength(2);
    expect(names.some((t) => t.includes('b@x.io'))).toBe(true);
  });

  it('the author tooltip names the basis, and says how much from each when both', () => {
    const { uBars, shown, F } = load(payload);
    const facts = [fact(F, { author: 'a@x.io', tokens: 3000, basis: 'ledger' }),
      fact(F, { author: 'a@x.io', tokens: 1000, basis: 'journal', ts: '2026-12-03T09' }),
      fact(F, { author: 'b@x.io', tokens: 500, basis: 'journal' })];
    const tipOf = (who) => {
      const row = rows(uBars(facts, 'author', 'By author'))
        .find((r) => textOf(r).includes(who));
      row.handlers.mouseenter({});
      return shown.tip.map((n) => textOf(n)).join(' | ');
    };
    const both = tipOf('a@x.io');
    expect(both).toMatch(/basis.*ledger 3\.0K \(75%\), journal 1\.0K \(25%\)/);
    expect(both).toContain(WORDS.journal);
    const only = tipOf('b@x.io');
    expect(only).toMatch(/basis.*journal/);
    expect(only).not.toMatch(/ledger/);
  });

  it('the person header says the basis, and a fact naming none reads as not recorded', () => {
    const { uPersonBasis, F, ctx } = load(payload, { author: 'a@x.io' });
    vm.runInContext('USAGE.facts = ' + JSON.stringify([
      fact(F, { author: 'a@x.io', tokens: 3000, basis: 'ledger' }),
      fact(F, { author: 'a@x.io', tokens: 1000, basis: 'journal' })]) + ';', ctx);
    const line = textOf({ kids: uPersonBasis() });
    expect(line).toMatch(/^Basis: ledger 3\.0K \(75%\), journal 1\.0K \(25%\)/);
    // SECOND DIRECTION: no basis column in the payload is said, never read as ledger.
    const bare = fact(F, { author: 'a@x.io', tokens: 10, basis: undefined });
    vm.runInContext('USAGE.facts = ' + JSON.stringify([bare.slice(0, 11)]) + ';', ctx);
    expect(textOf({ kids: uPersonBasis() })).toMatch(/^Basis: not recorded/);
  });
});

describe('the hour views leave journal facts out and say so', () => {
  it('the hourly series excludes the journal facts and the note states what was left out', () => {
    const { uHourFacts, uHourNote, F } = load(payload);
    const facts = [fact(F, { author: 'a@x.io', tokens: 3000, basis: 'ledger' }),
      fact(F, { author: 'b@x.io', tokens: 1000, basis: 'journal', ts: '2026-12-02T17' })];
    const hourly = uHourFacts(facts);
    expect(hourly.facts.map((f) => f[F.author])).toEqual(['a@x.io']);
    expect(hourly.left).toEqual({ n: 1, tokens: 1000 });
    const note = textOf(uHourNote(hourly.left, 4000));
    expect(note).toContain('1.0K tokens');
    expect(note).toContain('one timestamp per session');
    expect(uHourNote(uHourFacts(facts.slice(0, 1)).left, 3000)).toBeNull();
  });
});

describe('where the facts were read from is stated, and a journal that was not read is said', () => {
  const noteOf = (factBasis) => {
    const { uBasisNote } = load(Object.assign({}, payload, { factBasis }));
    const n = uBasisNote();
    return n && { text: textOf(n), attrs: n.attrs };
  };

  it('a read failure renders a visible line carrying the reason', () => {
    const n = noteOf({ words: WORDS, sessions: null, readError: 'IOError: journal gone' });
    expect(n.attrs['data-basis-error']).toBe('1');
    expect(n.text).toContain('IOError: journal gone');
    expect(n.text).toContain('ledger\'s alone');
  });

  it('a clean read renders the sessions sentence, with its no-author count', () => {
    const sessions = '1 session(s) from the ledger, 1 from the journal\'s session.ran rows; '
      + '1 session(s) carry no author and count toward no person';
    const n = noteOf({ words: WORDS, sessions, readError: null });
    expect(n.attrs['data-basis-sessions']).toBe('1');
    expect(n.text).toContain('carry no author');
  });

  it('a payload with no factBasis renders nothing', () => {
    expect(noteOf(null)).toBeNull();
  });
});

describe('renderUsage puts that line on screen', () => {
  const containerElement = () => {
    const e = recordingElement('div');
    e.querySelector = () => null;
    Object.defineProperty(e, 'textContent', { set() { this.kids = []; }, get() { return ''; } });
    return e;
  };
  const render = (usage) => {
    const { ctx } = load(usage);
    const box = containerElement();
    ctx.document.querySelector = () => box;
    vm.runInContext('renderUsage()', ctx);
    return textOf(box);
  };
  const err = { words: WORDS, sessions: null, readError: 'IOError: journal gone' };

  it('on the empty exit, where no row can carry it', () => {
    expect(render({ enabled: true, facts: [], factBasis: err })).toContain('journal gone');
  });

  it('under the context line when facts exist, and not when the journal was read', () => {
    const { F } = load(payload);
    const facts = [fact(F, { author: 'a@x.io', tokens: 3000, basis: 'ledger' })];
    const base = Object.assign({}, payload, { enabled: true, facts, counts: {}, taskMeta: {} });
    expect(render(Object.assign({}, base, { factBasis: err }))).toContain('journal gone');
    expect(render(Object.assign({}, base, { factBasis: Object.assign({}, err, {
      readError: null, sessions: '1 session(s) from the ledger, 0 from the journal' }) })))
      .toContain('Sessions by basis: 1 session(s) from the ledger');
  });
});
