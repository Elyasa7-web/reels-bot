// Counting the audience's vote from comments. Pure functions (tests/).
const FOLD = { ı: "i", ş: "s", ğ: "g", ç: "c", ö: "o", ü: "u", â: "a", î: "i", û: "u" };

/** "KOŞŞŞ!" → "kos!": Turkish lower case, no accents, repeated letters once. */
export const fold = (text) => String(text || "").replace(/İ/g, "i").replace(/I/g, "ı").toLowerCase()
  .replace(/[ışğçöüâîû]/g, (c) => FOLD[c]).replace(/([a-z])\1+/g, "$1");

const ENDINGS = /^(|in|iniz|un|unuz|sin|sun|alim|elim|ar|er|arim|erim)$/;   // kal, kalın, kalsın, koşsun, kalalım
const NOT = /^m[ae](|sin|yin|yalim|yelim)$/;                                  // kalma, gitmesin

/** The choice a comment votes for, or null. "kalma" counts for the other choice. */
export function voteOf(text, choices) {
  for (const word of fold(text).match(/[a-z]+/g) || []) {
    for (const choice of choices) {
      const root = fold(choice);
      if (!word.startsWith(root)) continue;
      const rest = word.slice(root.length);
      if (ENDINGS.test(rest)) return choice;
      if (NOT.test(rest)) return choices.find((c) => c !== choice) || null;
    }
  }
  return null;
}

/** One vote per person: their first comment that names a choice. */
export function countVotes(comments, choices) {
  const seen = new Set(), counted = [];
  for (const c of [...comments].sort((a, b) => String(a.at).localeCompare(String(b.at)))) {
    const vote = voteOf(c.text, choices), who = c.who || c.user || c.id;
    if (!vote || seen.has(who)) continue;
    seen.add(who);
    counted.push(vote);
  }
  return Object.fromEntries(choices.map((c) => [c, counted.filter((v) => v === c).length]));
}

/** What the next episode says about the decision the owner picked. */
export function resultOf(votes, choice) {
  const total = Object.values(votes).reduce((a, b) => a + b, 0), own = votes[choice] || 0;
  const byAudience = own > 0 && own === Math.max(...Object.values(votes));
  return { winner: choice, votes, total, percent: total ? Math.round((100 * own) / total) : null, byAudience };
}
