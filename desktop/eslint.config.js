const globals = ['window', 'document', 'localStorage', 'fetch', 'setTimeout', 'clearTimeout', 'crypto', 'structuredClone', 'FormData', 'DOMParser', 'ResizeObserver', 'IntersectionObserver'];

module.exports = [
  {
    files: ['ui/js/*.js'],
    languageOptions: {sourceType: 'module', ecmaVersion: 'latest', globals: Object.fromEntries(globals.map(x => [x, 'readonly']))},
    rules: {
      'no-undef': 'error',
      'no-unused-vars': 'error',
      'no-eval': 'error',
      'no-implied-eval': 'error',
      'no-new-func': 'error',
      'prefer-const': 'error',
      eqeqeq: 'error',
      'no-restricted-properties': [
        'error',
        ...['innerHTML', 'outerHTML', 'insertAdjacentHTML'].map(property => ({property, message: 'Разметка строится через h() из dom.js'})),
      ],
    },
  },
];
