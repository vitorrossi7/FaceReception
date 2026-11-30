export const THRESHOLD = 0.48;
const MARGIN = 0.06;

export function distance(a, b) {
  if (a.length !== 128 || b.length !== 128) throw new Error('Descritor inválido.');
  return Math.sqrt(a.reduce((sum, value, i) => sum + (value - b[i]) ** 2, 0));
}

export function matchFace(descriptor, people, {requiredSamples = 1} = {}) {
  const ranked = people.map(person => {
    const distances = person.samples.map(sample => distance(descriptor, sample.descriptor));
    distances.sort((a, b) => a - b);
    return {person, distance: distances[requiredSamples - 1] ?? Infinity};
  }).sort((a, b) => a.distance - b.distance);
  const best = ranked[0];
  if (!best || best.distance > THRESHOLD || (ranked[1] && ranked[1].distance - best.distance < MARGIN)) return null;
  return best.person;
}
