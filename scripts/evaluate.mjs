import {readFile} from 'node:fs/promises';
import {matchFace} from '../app/matcher.mjs';

function isDescriptor(value) {
  return Array.isArray(value) && value.length === 128 && value.every(Number.isFinite);
}

async function main() {
  const path = process.argv[2];
  if (!path) throw new Error('Uso: node scripts/evaluate.mjs caminho-do-conjunto.json');
  const {people, queries} = JSON.parse(await readFile(path, 'utf8'));
  if (!Array.isArray(people) || !people.length || !Array.isArray(queries) || !queries.length) {
    throw new Error('Informe pelo menos um cadastro e uma consulta.');
  }
  const ids = new Set();
  for (const person of people) {
    if (typeof person?.id !== 'string' || !person.id || ids.has(person.id) ||
        !Array.isArray(person.samples) || person.samples.length !== 3 ||
        !person.samples.every(sample => isDescriptor(sample?.descriptor))) {
      throw new Error('Cada cadastro precisa de um ID único e três descritores válidos.');
    }
    ids.add(person.id);
  }
  for (const query of queries) {
    if (!isDescriptor(query?.descriptor) || (query.expectedId !== null && !ids.has(query.expectedId))) {
      throw new Error('Cada consulta precisa de um descritor e de um ID cadastrado ou null.');
    }
  }
  const rows = [1, 2].map(requiredSamples => {
    const counts = {
      amostras: requiredSamples, acertos: 0, nomesErrados: 0, cadastradosRejeitados: 0,
      desconhecidosAceitos: 0, desconhecidosRejeitados: 0
    };
    for (const {descriptor, expectedId} of queries) {
      const actualId = matchFace(descriptor, people, {requiredSamples})?.id ?? null;
      if (expectedId === null) {
        counts[actualId === null ? 'desconhecidosRejeitados' : 'desconhecidosAceitos']++;
      } else if (actualId === expectedId) counts.acertos++;
      else counts[actualId === null ? 'cadastradosRejeitados' : 'nomesErrados']++;
    }
    return counts;
  });
  console.table(rows);
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
