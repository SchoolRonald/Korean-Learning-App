// Revised Romanization of Korean. It follows pronunciation, so it applies the sound changes between
// syllables that spelling alone decides. It cannot know changes that depend on the word (the ㄴ added
// in 서울역, or 맛없다 read as 마덥다), and, as the system does, it does not show tensed consonants.
const romanize = (() => {
  const ONSETS = [..."ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"];
  const CODAS = ["", ..."ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"];
  const ONSET_LATIN = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"];
  const VOWEL_LATIN = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we",
    "wi", "yu", "eu", "ui", "i"];
  const CODA_LATIN = { "": "", ㄱ: "k", ㄴ: "n", ㄷ: "t", ㄹ: "l", ㅁ: "m", ㅂ: "p", ㅇ: "ng" };
  const I_VOWEL = 20;
  const CLUSTERS = { ㄳ: "ㄱㅅ", ㄵ: "ㄴㅈ", ㄶ: "ㄴㅎ", ㄺ: "ㄹㄱ", ㄻ: "ㄹㅁ", ㄼ: "ㄹㅂ", ㄽ: "ㄹㅅ", ㄾ: "ㄹㅌ", ㄿ: "ㄹㅍ",
    ㅀ: "ㄹㅎ", ㅄ: "ㅂㅅ" };
  // The one sound a final consonant (or pair) keeps when no vowel follows.
  const SOUND = { ㄲ: "ㄱ", ㅋ: "ㄱ", ㄳ: "ㄱ", ㄺ: "ㄱ", ㄵ: "ㄴ", ㄶ: "ㄴ", ㅅ: "ㄷ", ㅆ: "ㄷ", ㅈ: "ㄷ", ㅊ: "ㄷ", ㅌ: "ㄷ",
    ㅎ: "ㄷ", ㄼ: "ㄹ", ㄽ: "ㄹ", ㄾ: "ㄹ", ㅀ: "ㄹ", ㄻ: "ㅁ", ㅍ: "ㅂ", ㄿ: "ㅂ", ㅄ: "ㅂ" };
  const ASPIRATED = { ㄱ: "ㅋ", ㄷ: "ㅌ", ㅈ: "ㅊ", ㅅ: "ㅆ" };
  const NASAL = { ㄱ: "ㅇ", ㄷ: "ㄴ", ㅂ: "ㅁ" };

  function split(ch) {
    const code = ch.codePointAt(0) - 0xac00;
    if (code < 0 || code > 11171) return null;
    return { onset: ONSETS[Math.floor(code / 588)], vowel: Math.floor(code / 28) % 21, coda: CODAS[code % 28] };
  }

  function join(a, b) {
    if (["ㅎ", "ㄶ", "ㅀ"].includes(a.coda)) {
      const rest = { ㅎ: "", ㄶ: "ㄴ", ㅀ: "ㄹ" }[a.coda];
      if (ASPIRATED[b.onset]) {
        b.onset = ASPIRATED[b.onset];
        a.coda = rest;
      } else if (b.onset === "ㅇ") {
        a.coda = rest;
      } else if (b.onset === "ㄴ") {
        a.coda = rest || "ㄴ";
      }
    }
    if (b.onset === "ㅇ") {
      if (!a.coda || a.coda === "ㅇ") return;
      const pair = CLUSTERS[a.coda];
      let moved = pair ? pair[1] : a.coda;
      a.coda = pair ? pair[0] : "";
      if (b.vowel === I_VOWEL) moved = { ㄷ: "ㅈ", ㅌ: "ㅊ" }[moved] || moved;
      b.onset = moved;
      return;
    }
    if (a.coda === "ㄺ" && b.onset === "ㄱ") a.coda = "ㄹ";
    a.coda = SOUND[a.coda] || a.coda;
    if (b.onset === "ㄹ") {
      if (a.coda === "ㄴ") a.coda = "ㄹ";
      else if (["ㄱ", "ㄷ", "ㅂ", "ㅁ", "ㅇ"].includes(a.coda)) b.onset = "ㄴ";
    } else if (b.onset === "ㄴ" && a.coda === "ㄹ") {
      b.onset = "ㄹ";
    }
    if ((b.onset === "ㄴ" || b.onset === "ㅁ") && NASAL[a.coda]) a.coda = NASAL[a.coda];
  }

  function word(syllables) {
    for (let i = 0; i + 1 < syllables.length; i++) join(syllables[i], syllables[i + 1]);
    let out = "";
    let previous = "";
    for (const s of syllables) {
      const coda = SOUND[s.coda] || s.coda;
      const onset = s.onset === "ㄹ" && previous === "ㄹ" ? "l" : ONSET_LATIN[ONSETS.indexOf(s.onset)];
      out += onset + VOWEL_LATIN[s.vowel] + CODA_LATIN[coda];
      previous = coda;
    }
    return out;
  }

  // Everything that is not a Hangul syllable (spaces, digits, punctuation, blanks) stays as it is.
  return (text) => {
    let out = "";
    let run = [];
    for (const ch of text.normalize("NFC")) {
      const syllable = split(ch);
      if (syllable) {
        run.push(syllable);
      } else {
        out += word(run) + ch;
        run = [];
      }
    }
    return out + word(run);
  };
})();

if (typeof module !== "undefined") module.exports = romanize;
