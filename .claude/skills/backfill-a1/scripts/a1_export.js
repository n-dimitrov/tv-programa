// A1 Xplore TV guide export — run in the user's logged-in tab on
// https://new.a1xploretv.bg/tvguide via the Chrome javascript tool.
//
// STEP 1: run the HOOK block, then click the "previous day" arrow in the guide
//         so the page makes one GraphQL request (this captures the session
//         headers in window.__cap — never print or return them).
// STEP 2: run the EXPORT block with the wanted dates. It downloads
//         a1-epg-<first>_<last>.json to ~/Downloads.

// ---------------------------------------------------------------- HOOK
window.__cap = [];
(function () {
  const of = window.fetch;
  window.fetch = function (u, o) {
    try {
      if (String(u.url || u).includes('graphql')) window.__cap.push({ u: String(u.url || u), o });
    } catch (e) {}
    return of.apply(this, arguments);
  };
})();
'hooked';

// -------------------------------------------------------------- EXPORT
// Our channel id -> A1 channel id. Channels missing from the account's
// "Всички" list (HBO, Cinemax, ...) still answer the direct channel(id) query.
// Plain "filmbox" does not exist on A1.
const A1 = {
  bnt: 231, bnt2: 105, 'bnt-hd': 168, 'bnt-world': 106, 'nova-tv': 154, btv: 165,
  amc: 180, axn: 80, cinemax: 163, 'cinemax-2': 164, diema: 9, 'epic-drama': 200,
  'filmbox-extra': 84, 'filmbox-stars': 155, hbo: 160, 'hbo-comedy': 161, 'hbo-3': 162,
  kinonova: 14, moviestar: 216, nostalgia: 181, 'star-channel': 175, 'star-life': 176,
  'viasat-kino': 29, 'btv-action': 166, 'btv-cinema': 7, 'btv-comedy': 6,
  'diema-sport': 171, 'diema-sport-2': 172, 'diema-sport-3': 186, eurosport: 152,
  eurosport2: 39, 'max-sport-1': 35, 'max-sport-2': 12, 'max-sport-3': 11,
  'max-sport-4': 10, 'nova-sport': 169, 'ring-bg': 167, '24kitchen': 194,
  'national-geographic': 22,
};
const DAYS = ['2026-12-08', '2026-12-09']; // <- edit

const cap = window.__cap[0];
if (!cap) throw new Error('No captured request - run HOOK, then click the previous-day arrow');
const { signal, ...opts } = cap.o; // the page aborts its own signal; drop it
const gql = async (query, variables) =>
  (await fetch(cap.u, { ...opts, body: JSON.stringify({ query, variables }) })).json();

// Sofia UTC offset for a given day (+02:00 winter, +03:00 summer)
const offset = (day) =>
  new Intl.DateTimeFormat('en', { timeZone: 'Europe/Sofia', timeZoneName: 'longOffset' })
    .formatToParts(new Date(day + 'T12:00:00Z'))
    .find((p) => p.type === 'timeZoneName').value.replace('GMT', '') || '+00:00';

const Q = `query($id:ID!,$s:Date!,$d:[Int]!){channel(id:$id){id title
  eventBlocks(start:$s,blockDurations:$d){items{id title start end
    metadata{originalTitle country year genre{title} actors directors
      episodeInfo{season number}}}}}}`;

const out = {};
const problems = [];
for (const day of DAYS) {
  out[day] = {};
  for (const [ours, id] of Object.entries(A1)) {
    const j = await gql(Q, { id: String(id), s: `${day}T00:00:00${offset(day)}`, d: [86400] });
    const ch = j.data && j.data.channel;
    if (!ch) { problems.push(`${day} ${ours}: ${j.errors ? j.errors[0].debugMessage || j.errors[0].message : 'no data'}`); continue; }
    out[day][ours] = {
      title: ch.title,
      ev: (ch.eventBlocks || []).flatMap((b) => b.items || []).map((it) => {
        const m = it.metadata || {};
        return {
          id: it.id, t: it.title, s: it.start, e: it.end,
          m: {
            ot: m.originalTitle || '', c: m.country || '', y: m.year || '',
            g: (m.genre && m.genre.title) || '', a: (m.actors || []).slice(0, 4),
            r: m.directors || [],
            sn: m.episodeInfo ? m.episodeInfo.season : null,
            ep: m.episodeInfo ? m.episodeInfo.number : null,
          },
        };
      }),
    };
  }
}
const a = document.createElement('a');
a.href = URL.createObjectURL(new Blob([JSON.stringify(out)], { type: 'application/json' }));
a.download = `a1-epg-${DAYS[0]}_${DAYS[DAYS.length - 1]}.json`;
document.body.appendChild(a); a.click(); a.remove();
JSON.stringify({
  problems: problems.slice(0, 5),
  counts: Object.fromEntries(Object.entries(out).map(([d, c]) =>
    [d, Object.keys(c).length + ' ch / ' + Object.values(c).reduce((n, x) => n + x.ev.length, 0) + ' ev'])),
});
