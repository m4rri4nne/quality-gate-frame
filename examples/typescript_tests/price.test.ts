import { describe, it, expect } from 'vitest';
import { total } from './price';

describe('price', () => {
  it('sums', () => {
    expect(total([1, 2])).toBe(3);
  });

  it('is defined', () => {
    expect(total([])).toBeDefined();
  });

  it.each([[1], [2]])('doubles %s', (n) => {
    expect(n * 2).toBeGreaterThan(n);
  });
});
