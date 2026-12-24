const UPPERCASE = "ABCDEFGHJKLMNPQRSTUVWXYZ";
const LOWERCASE = "abcdefghijkmnpqrstuvwxyz";
const DIGITS = "23456789";
const SPECIALS = "-_.+";
const ALL = UPPERCASE + LOWERCASE + DIGITS + SPECIALS;
const ALPHANUMERIC = UPPERCASE + LOWERCASE + DIGITS;

function randomInt(max: number): number {
  const limit = Math.floor(0x100000000 / max) * max;
  const buffer = new Uint32Array(1);
  while (true) {
    crypto.getRandomValues(buffer);
    const value = buffer[0]!;
    if (value < limit) return value % max;
  }
}

function pick(alphabet: string): string {
  return alphabet.charAt(randomInt(alphabet.length));
}

function isAlphanumeric(char: string): boolean {
  return ALPHANUMERIC.includes(char);
}

export function generatePassword(length = 24): string {
  if (!Number.isInteger(length) || length < 4) {
    throw new Error("Password length must be an integer of at least 4");
  }
  while (true) {
    const chars = [
      pick(UPPERCASE),
      pick(LOWERCASE),
      pick(DIGITS),
      pick(SPECIALS),
    ];
    while (chars.length < length) {
      chars.push(pick(ALL));
    }
    for (let i = chars.length - 1; i > 0; i -= 1) {
      const j = randomInt(i + 1);
      const swap = chars[i]!;
      chars[i] = chars[j]!;
      chars[j] = swap;
    }
    if (
      isAlphanumeric(chars[0]!) &&
      isAlphanumeric(chars[chars.length - 1]!)
    ) {
      return chars.join("");
    }
  }
}
