import test from 'node:test';
import assert from 'node:assert/strict';
import {distance, matchFace} from '../app/matcher.mjs';
const vector = value => Array(128).fill(value);
const person = (id, value) => ({id, name: id, samples: [{descriptor: vector(value)}]});
test('reconhece a correspondência mais próxima', () => {
  assert.equal(matchFace(vector(.01), [person('Ana', 0), person('Bia', .2)]).name, 'Ana');
});
test('rosto desconhecido ou base vazia não produz identidade', () => {
  assert.equal(matchFace(vector(.3), [person('Ana', 0)]), null);
  assert.equal(matchFace(vector(0), []), null);
});
test('correspondências ambíguas não produzem identidade', () => {
  assert.equal(matchFace(vector(.01), [person('Ana', 0), person('Bia', .02)]), null);
});
test('usa todas as amostras de cada cadastro', () => {
  const ana = person('Ana', .4); ana.samples.push({descriptor: vector(0)});
  assert.equal(matchFace(vector(.01), [ana]).name, 'Ana');
});
test('distância exige descritores de 128 posições', () => {
  assert.equal(distance(vector(0), vector(0)), 0);
  assert.throws(() => distance([], vector(0)), /inválido/);
});

test('a regra de duas amostras rejeita correspondência isolada', () => {
  const ana = person('Ana', 0);
  ana.samples.push({descriptor: vector(.2)}, {descriptor: vector(.3)});
  assert.equal(matchFace(vector(.01), [ana]), ana);
  assert.equal(matchFace(vector(.01), [ana], {requiredSamples: 2}), null);
  ana.samples[1].descriptor = vector(.02);
  assert.equal(matchFace(vector(.01), [ana], {requiredSamples: 2}), ana);
});
