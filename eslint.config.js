/**
 * Static correctness lint for everything the project ships or runs.
 *
 * The node lane never executed `static/app.js`, so a one-identifier rename miss
 * (`sliderIds`) shipped a `ReferenceError`.  These rules are correctness only:
 * no style, no formatting, no TypeScript.  Each file group declares the globals
 * of its runtime; bare-module imports (`three`, `three/addons/...`) resolve
 * through the import map at run time, and `no-undef` does not resolve imports,
 * so no resolver is needed.
 */

import globals from 'globals';

/** Undeclared identifiers and the other early-error classes. */
const correctness = {
  'no-undef': 'error',
  'no-redeclare': 'error',
  'no-const-assign': 'error',
  'no-dupe-keys': 'error',
  'no-unreachable': 'error',
  'no-dupe-args': 'error',
  'no-func-assign': 'error',
  'no-import-assign': 'error',
  'no-self-assign': 'error',
  'no-unsafe-negation': 'error',
};

export default [
  {
    ignores: ['node_modules/', 'static/vendor/', 'openspec/'],
  },
  {
    files: ['static/**/*.js'],
    ignores: ['static/wax_worker.js'],
    languageOptions: {
      sourceType: 'module',
      ecmaVersion: 'latest',
      globals: { ...globals.browser },
    },
    rules: correctness,
  },
  {
    files: ['static/wax_worker.js'],
    languageOptions: {
      sourceType: 'module',
      ecmaVersion: 'latest',
      globals: { ...globals.worker },
    },
    rules: correctness,
  },
  {
    files: ['tests/**/*.mjs', 'scripts/**/*.mjs'],
    languageOptions: {
      sourceType: 'module',
      ecmaVersion: 'latest',
      globals: { ...globals.node },
    },
    rules: correctness,
  },
];
