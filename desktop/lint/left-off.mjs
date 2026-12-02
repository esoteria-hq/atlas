// The built-in rules the desktop's lint leaves off, each with why; lint/config.mjs turns on every
// other rule `bun lint` has. A rule left off for its findings goes on once they're fixed.
export const LEFT_OFF = {
  "bun/format": "5 findings, written the other way here",
  "bun/no-array-just-to-count": "5 findings, written the other way here",
  "bun/no-console-window-flash": "41 findings, written the other way here",
  "bun/no-cwd-dependent-path": "2 findings, written the other way here",
  "bun/no-eager-dynamic-import": "15 findings, written the other way here",
  "bun/no-env-at-module-scope": "10 findings, written the other way here",
  "bun/no-literal-temp-dir": "11 findings, written the other way here",
  "bun/no-side-effects-on-import": "96 findings, written the other way here",
  "bun/no-unhandled-emitter-errors": "1 findings, written the other way here",
  "bun/no-unportable-commands": "6 findings, written the other way here",
  "bun/no-useless-spread-fallback": "166 findings, written the other way here",
  "bun/prefer-builtin-sleep": "127 findings, written the other way here",
  "bun/prefer-timeout-signal": "1 findings, written the other way here",
  "bun/prefer-url-for-sibling-files": "61 findings, written the other way here",
  "bun/react-no-latest-value-ref": "22 findings, written the other way here",
  "bun/react-prefer-updater-function": "13 findings, written the other way here",
  "bun:test/consistent-test-filename":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/consistent-test-it":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/expect-expect":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/max-expects":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/max-nested-describe":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-alias-methods":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-commented-out-tests":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-conditional-expect":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-conditional-in-test":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-conditional-tests":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-disabled-tests":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-done-callback":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-duplicate-hooks":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-export":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-focused-tests":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-hooks":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-identical-title":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-interpolation-in-snapshots":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-large-snapshots":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-restricted-jest-methods":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-restricted-matchers":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-standalone-expect":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-test-prefixes":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-test-return-statement":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/no-unneeded-async-expect-function":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/padding-around-after-all-blocks":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/padding-around-test-blocks":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-called-once":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-called-times":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-called-with":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-comparison-matcher":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-describe-function-title":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-each":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-ending-with-an-expect":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-equality-matcher":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-expect-assertions":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-expect-resolves":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-expect-type-of":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-hooks-in-order":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-hooks-on-top":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-lowercase-title":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-mock-promise-shorthand":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-mock-return-shorthand":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-snapshot-hint":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-spy-on":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-strict-boolean-matchers":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-strict-equal":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-be":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-be-falsy":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-be-truthy":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-contain":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-have-been-called":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-have-been-called-times":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-to-have-length":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/prefer-todo":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/require-hook":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/require-mock-type-parameters":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/require-test-timeout":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/require-to-throw-message":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/require-top-level-describe":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/valid-describe-callback":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/valid-expect":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/valid-expect-in-promise":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/valid-title":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "bun:test/warn-todo":
    "the tests are written to Vitest's API, which bun test runs, and vitest/* checks them",
  "eslint/accessor-pairs": "pedantic: 1 findings, stricter than the desktop's style",
  "eslint/array-callback-return": "pedantic: 2 findings, stricter than the desktop's style",
  "eslint/arrow-body-style": "style: 3 findings, written the other way here (layout is bun fmt's)",
  "eslint/camelcase": "6,204 findings, written the other way here",
  "eslint/capitalized-comments":
    "style: 5,808 findings, written the other way here (layout is bun fmt's)",
  "eslint/class-methods-use-this":
    "restriction: 96 findings, a ban on what the desktop uses on purpose",
  "eslint/complexity": "restriction: 99 findings, a ban on what the desktop uses on purpose",
  "eslint/consistent-return":
    "115 findings, reported as typescript/consistent-return, which is off for them",
  "eslint/curly": "style: 6,259 findings, written the other way here (layout is bun fmt's)",
  "eslint/default-case": "restriction: 34 findings, a ban on what the desktop uses on purpose",
  "eslint/default-param-last":
    "style: 5 findings, written the other way here (layout is bun fmt's)",
  "eslint/dot-notation": "429 findings, reported as typescript/dot-notation, which is off for them",
  "eslint/eqeqeq": "pedantic: 37 findings, stricter than the desktop's style",
  "eslint/func-names": "style: 23 findings, written the other way here (layout is bun fmt's)",
  "eslint/func-style": "style: 4,406 findings, written the other way here (layout is bun fmt's)",
  "eslint/id-length": "style: 3,323 findings, written the other way here (layout is bun fmt's)",
  "eslint/init-declarations":
    "style: 180 findings, written the other way here (layout is bun fmt's)",
  "eslint/logical-assignment-operators":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "eslint/max-classes-per-file": "pedantic: 27 findings, stricter than the desktop's style",
  "eslint/max-depth": "pedantic: 6 findings, stricter than the desktop's style",
  "eslint/max-lines": "pedantic: 259 findings, stricter than the desktop's style",
  "eslint/max-lines-per-function": "pedantic: 1,029 findings, stricter than the desktop's style",
  "eslint/max-params": "style: 200 findings, written the other way here (layout is bun fmt's)",
  "eslint/max-statements":
    "style: 1,832 findings, written the other way here (layout is bun fmt's)",
  "eslint/new-cap": "style: 30 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-await-in-loop": "perf: 319 findings to fix first (ESO-309)",
  "eslint/no-bitwise": "restriction: 92 findings, a ban on what the desktop uses on purpose",
  "eslint/no-console": "restriction: 52 findings, a ban on what the desktop uses on purpose",
  "eslint/no-continue": "style: 147 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-duplicate-imports":
    "style: 61 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-empty-function":
    "restriction: 232 findings, a ban on what the desktop uses on purpose",
  "eslint/no-eq-null": "restriction: 37 findings, a ban on what the desktop uses on purpose",
  "eslint/no-implicit-coercion":
    "style: 301 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-inline-comments": "pedantic: 113 findings, stricter than the desktop's style",
  "eslint/no-loop-func": "pedantic: 3 findings, stricter than the desktop's style",
  "eslint/no-magic-numbers":
    "style: 14,680 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-multi-assign": "style: 9 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-negated-condition": "pedantic: 74 findings, stricter than the desktop's style",
  "eslint/no-nested-ternary":
    "style: 393 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-new": "suspicious: 1 findings to fix first (ESO-309)",
  "eslint/no-new-func": "style: 1 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-param-reassign": "restriction: 10 findings, a ban on what the desktop uses on purpose",
  "eslint/no-plusplus": "restriction: 191 findings, a ban on what the desktop uses on purpose",
  "eslint/no-promise-executor-return": "pedantic: 189 findings, stricter than the desktop's style",
  "eslint/no-script-url": "style: 4 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-sequences": "restriction: 4 findings, a ban on what the desktop uses on purpose",
  "eslint/no-shadow": "suspicious: 129 findings to fix first (ESO-309)",
  "eslint/no-template-curly-in-string":
    "style: 10 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-ternary": "style: 4,964 findings, written the other way here (layout is bun fmt's)",
  "eslint/no-undefined": "restriction: 1,624 findings, a ban on what the desktop uses on purpose",
  "eslint/no-underscore-dangle": "suspicious: 28 findings to fix first (ESO-309)",
  "eslint/no-unmodified-loop-condition": "suspicious: 1 findings to fix first (ESO-309)",
  "eslint/no-unneeded-ternary": "suspicious: 1 findings to fix first (ESO-309)",
  "eslint/no-use-before-define":
    "restriction: 2,279 findings, a ban on what the desktop uses on purpose",
  "eslint/no-useless-concat": "suspicious: 1 findings to fix first (ESO-309)",
  "eslint/no-useless-return": "pedantic: 2 findings, stricter than the desktop's style",
  "eslint/no-void": "restriction: 652 findings, a ban on what the desktop uses on purpose",
  "eslint/object-shorthand": "style: 10 findings, written the other way here (layout is bun fmt's)",
  "eslint/one-var": "style: 17,206 findings, written the other way here (layout is bun fmt's)",
  "eslint/prefer-arrow-callback":
    "style: 1 findings, written the other way here (layout is bun fmt's)",
  "eslint/prefer-destructuring":
    "style: 268 findings, written the other way here (layout is bun fmt's)",
  "eslint/prefer-exponentiation-operator":
    "style: 6 findings, written the other way here (layout is bun fmt's)",
  "eslint/prefer-named-capture-group":
    "style: 408 findings, written the other way here (layout is bun fmt's)",
  "eslint/prefer-template": "style: 58 findings, written the other way here (layout is bun fmt's)",
  "eslint/require-atomic-updates": "77 findings, written the other way here",
  "eslint/require-await": "pedantic: 64 findings, stricter than the desktop's style",
  "eslint/require-unicode-regexp": "pedantic: 2,815 findings, stricter than the desktop's style",
  "eslint/sort-imports": "style: 4,645 findings, written the other way here (layout is bun fmt's)",
  "eslint/sort-keys": "style: 9,300 findings, written the other way here (layout is bun fmt's)",
  "eslint/sort-vars": "pedantic: 46 findings, stricter than the desktop's style",
  "import/consistent-type-specifier-style":
    "style: 1,290 findings, written the other way here (layout is bun fmt's)",
  "import/default": "correctness: 1 findings to fix first (ESO-309)",
  "import/dynamic-import-chunkname": "133 findings, written the other way here",
  "import/exports-last": "style: 2,191 findings, written the other way here (layout is bun fmt's)",
  "import/first": "style: 31 findings, written the other way here (layout is bun fmt's)",
  "import/group-exports": "style: 5,211 findings, written the other way here (layout is bun fmt's)",
  "import/max-dependencies": "pedantic: 186 findings, stricter than the desktop's style",
  "import/newline-after-import":
    "style: 15 findings, written the other way here (layout is bun fmt's)",
  "import/no-anonymous-default-export":
    "style: 3 findings, written the other way here (layout is bun fmt's)",
  "import/no-cycle": "restriction: 48 findings, a ban on what the desktop uses on purpose",
  "import/no-default-export": "restriction: 10 findings, a ban on what the desktop uses on purpose",
  "import/no-duplicates": "style: 27 findings, written the other way here (layout is bun fmt's)",
  "import/no-internal-modules": "32 findings, written the other way here",
  "import/no-named-export":
    "style: 5,971 findings, written the other way here (layout is bun fmt's)",
  "import/no-namespace": "style: 12 findings, written the other way here (layout is bun fmt's)",
  "import/no-nodejs-modules":
    "style: 562 findings, written the other way here (layout is bun fmt's)",
  "import/no-relative-packages": "2 findings, written the other way here",
  "import/no-relative-parent-imports":
    "restriction: 4,961 findings, a ban on what the desktop uses on purpose",
  "import/no-unassigned-import": "suspicious: 19 findings to fix first (ESO-309)",
  "import/no-unresolved": "6,422 findings, written the other way here",
  "import/order": "477 findings, written the other way here",
  "import/prefer-default-export":
    "style: 360 findings, written the other way here (layout is bun fmt's)",
  "import/unambiguous": "restriction: 3 findings, a ban on what the desktop uses on purpose",
  "jest/consistent-test-it": "the tests are Vitest's, and vitest/* checks them",
  "jest/expect-expect": "the tests are Vitest's, and vitest/* checks them",
  "jest/max-expects": "the tests are Vitest's, and vitest/* checks them",
  "jest/max-nested-describe": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-alias-methods": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-commented-out-tests": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-conditional-expect": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-conditional-in-test": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-confusing-set-timeout": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-deprecated-functions": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-disabled-tests": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-done-callback": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-duplicate-hooks": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-export": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-focused-tests": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-hooks": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-identical-title": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-interpolation-in-snapshots": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-jasmine-globals": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-large-snapshots": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-mocks-import": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-restricted-jest-methods": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-restricted-matchers": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-standalone-expect": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-test-prefixes": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-test-return-statement": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-unneeded-async-expect-function": "the tests are Vitest's, and vitest/* checks them",
  "jest/no-untyped-mock-factory": "the tests are Vitest's, and vitest/* checks them",
  "jest/padding-around-after-all-blocks": "the tests are Vitest's, and vitest/* checks them",
  "jest/padding-around-test-blocks": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-called-with": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-comparison-matcher": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-each": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-ending-with-an-expect": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-equality-matcher": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-expect-assertions": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-expect-resolves": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-hooks-in-order": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-hooks-on-top": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-importing-jest-globals": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-jest-mocked": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-lowercase-title": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-mock-promise-shorthand": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-mock-return-shorthand": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-snapshot-hint": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-spy-on": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-strict-equal": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-to-be": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-to-contain": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-to-have-been-called": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-to-have-been-called-times": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-to-have-length": "the tests are Vitest's, and vitest/* checks them",
  "jest/prefer-todo": "the tests are Vitest's, and vitest/* checks them",
  "jest/require-hook": "the tests are Vitest's, and vitest/* checks them",
  "jest/require-to-throw-message": "the tests are Vitest's, and vitest/* checks them",
  "jest/require-top-level-describe": "the tests are Vitest's, and vitest/* checks them",
  "jest/valid-describe-callback": "the tests are Vitest's, and vitest/* checks them",
  "jest/valid-expect": "the tests are Vitest's, and vitest/* checks them",
  "jest/valid-expect-in-promise": "the tests are Vitest's, and vitest/* checks them",
  "jest/valid-title": "the tests are Vitest's, and vitest/* checks them",
  "jsx_a11y/click-events-have-key-events": "correctness: 6 findings to fix first (ESO-309)",
  "jsx_a11y/control-has-associated-label": "correctness: 6 findings to fix first (ESO-309)",
  "jsx_a11y/interactive-supports-focus": "correctness: 5 findings to fix first (ESO-309)",
  "jsx_a11y/media-has-caption": "correctness: 3 findings to fix first (ESO-309)",
  "jsx_a11y/no-autofocus": "correctness: 10 findings to fix first (ESO-309)",
  "jsx_a11y/no-noninteractive-element-interactions":
    "correctness: 23 findings to fix first (ESO-309)",
  "jsx_a11y/no-noninteractive-tabindex": "correctness: 7 findings to fix first (ESO-309)",
  "jsx_a11y/no-redundant-roles": "correctness: 1 findings to fix first (ESO-309)",
  "jsx_a11y/no-static-element-interactions": "correctness: 32 findings to fix first (ESO-309)",
  "jsx_a11y/prefer-tag-over-role": "correctness: 183 findings to fix first (ESO-309)",
  "jsx_a11y/role-supports-aria-props": "correctness: 9 findings to fix first (ESO-309)",
  "nextjs/google-font-display": "not a Next.js app",
  "nextjs/google-font-preconnect": "not a Next.js app",
  "nextjs/inline-script-id": "not a Next.js app",
  "nextjs/next-script-for-ga": "not a Next.js app",
  "nextjs/no-assign-module-variable": "not a Next.js app",
  "nextjs/no-async-client-component": "not a Next.js app",
  "nextjs/no-before-interactive-script-outside-document": "not a Next.js app",
  "nextjs/no-css-tags": "not a Next.js app",
  "nextjs/no-document-import-in-page": "not a Next.js app",
  "nextjs/no-duplicate-head": "not a Next.js app",
  "nextjs/no-head-element": "not a Next.js app",
  "nextjs/no-head-import-in-document": "not a Next.js app",
  "nextjs/no-html-link-for-pages": "not a Next.js app",
  "nextjs/no-img-element": "not a Next.js app",
  "nextjs/no-page-custom-font": "not a Next.js app",
  "nextjs/no-script-component-in-head": "not a Next.js app",
  "nextjs/no-styled-jsx-in-document": "not a Next.js app",
  "nextjs/no-sync-scripts": "not a Next.js app",
  "nextjs/no-title-in-document-head": "not a Next.js app",
  "nextjs/no-typos": "not a Next.js app",
  "nextjs/no-unwanted-polyfillio": "not a Next.js app",
  "node/callback-return": "style: 4 findings, written the other way here (layout is bun fmt's)",
  "node/no-process-env": "restriction: 46 findings, a ban on what the desktop uses on purpose",
  "node/no-process-exit": "5 findings, written the other way here",
  "node/no-sync": "style: 902 findings, written the other way here (layout is bun fmt's)",
  "node/no-top-level-await": "restriction: 21 findings, a ban on what the desktop uses on purpose",
  "node/no-unsupported-features/es-builtins": "14 findings, written the other way here",
  "node/no-unsupported-features/es-syntax": "68 findings, written the other way here",
  "node/no-unsupported-features/node-builtins": "48 findings, written the other way here",
  "oxc/no-accumulating-spread": "perf: 2 findings to fix first (ESO-309)",
  "oxc/no-async-await": "restriction: 6,422 findings, a ban on what the desktop uses on purpose",
  "oxc/no-map-spread": "perf: 39 findings to fix first (ESO-309)",
  "oxc/no-optional-chaining":
    "restriction: 3,491 findings, a ban on what the desktop uses on purpose",
  "oxc/no-rest-spread-properties":
    "restriction: 2,445 findings, a ban on what the desktop uses on purpose",
  "prettier/prettier": "the format is bun fmt's",
  "promise/always-return": "suspicious: 71 findings to fix first (ESO-309)",
  "promise/avoid-new": "style: 288 findings, written the other way here (layout is bun fmt's)",
  "promise/catch-or-return": "restriction: 28 findings, a ban on what the desktop uses on purpose",
  "promise/no-callback-in-promise": "correctness: 2 findings to fix first (ESO-309)",
  "promise/no-nesting": "style: 4 findings, written the other way here (layout is bun fmt's)",
  "promise/no-promise-in-callback": "suspicious: 1 findings to fix first (ESO-309)",
  "promise/param-names": "style: 86 findings, written the other way here (layout is bun fmt's)",
  "promise/prefer-await-to-callbacks":
    "style: 86 findings, written the other way here (layout is bun fmt's)",
  "promise/prefer-await-to-then":
    "style: 285 findings, written the other way here (layout is bun fmt's)",
  "promise/prefer-catch": "style: 20 findings, written the other way here (layout is bun fmt's)",
  "promise/valid-params": "correctness: 1 findings to fix first (ESO-309)",
  "react/button-has-type": "restriction: 6 findings, a ban on what the desktop uses on purpose",
  "react/destructuring-assignment": "303 findings, written the other way here",
  "react/exhaustive-effect-dependencies": "suspicious: 31 findings to fix first (ESO-309)",
  "react/forbid-component-props":
    "restriction: 213 findings, a ban on what the desktop uses on purpose",
  "react/function-component-definition":
    "style: 18 findings, written the other way here (layout is bun fmt's)",
  "react/hook-use-state": "style: 54 findings, written the other way here (layout is bun fmt's)",
  "react/jsx-child-element-spacing": "18 findings, written the other way here",
  "react/jsx-curly-brace-presence":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "react/jsx-curly-newline": "42 findings, written the other way here",
  "react/jsx-filename-extension":
    "restriction: 448 findings, a ban on what the desktop uses on purpose",
  "react/jsx-handler-names":
    "style: 113 findings, written the other way here (layout is bun fmt's)",
  "react/jsx-indent": "9,775 findings, written the other way here",
  "react/jsx-indent-props": "6,746 findings, written the other way here",
  "react/jsx-key": "correctness: 11 findings to fix first (ESO-309)",
  "react/jsx-max-depth": "style: 1,034 findings, written the other way here (layout is bun fmt's)",
  "react/jsx-max-props-per-line": "2,212 findings, written the other way here",
  "react/jsx-newline": "2,794 findings, written the other way here",
  "react/jsx-no-bind": "1,270 findings, written the other way here",
  "react/jsx-no-constructed-context-values": "perf: 3 findings to fix first (ESO-309)",
  "react/jsx-no-leaked-render": "836 findings, written the other way here",
  "react/jsx-no-literals": "restriction: 1,120 findings, a ban on what the desktop uses on purpose",
  "react/jsx-no-useless-fragment": "pedantic: 10 findings, stricter than the desktop's style",
  "react/jsx-one-expression-per-line": "1,516 findings, written the other way here",
  "react/jsx-props-no-spreading":
    "style: 161 findings, written the other way here (layout is bun fmt's)",
  "react/jsx-sort-props": "5,752 findings, written the other way here",
  "react/no-array-index-key": "perf: 92 findings to fix first (ESO-309)",
  "react/no-danger": "restriction: 1 findings, a ban on what the desktop uses on purpose",
  "react/no-multi-comp": "restriction: 662 findings, a ban on what the desktop uses on purpose",
  "react/no-object-type-as-default-prop": "perf: 17 findings to fix first (ESO-309)",
  "react/no-react-children": "restriction: 2 findings, a ban on what the desktop uses on purpose",
  "react/no-unescaped-entities": "pedantic: 68 findings, stricter than the desktop's style",
  "react/no-unstable-nested-components": "suspicious: 4 findings to fix first (ESO-309)",
  "react/no-unused-prop-types": "11 findings, written the other way here",
  "react/only-export-components":
    "restriction: 370 findings, a ban on what the desktop uses on purpose",
  "react/prefer-read-only-props": "2,816 findings, written the other way here",
  "react/react-in-jsx-scope": "suspicious: 7,150 findings to fix first (ESO-309)",
  "react/require-default-props": "632 findings, written the other way here",
  "react/require-optimization": "2 findings, written the other way here",
  "react/sort-comp": "2 findings, written the other way here",
  "react/state-in-constructor":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "react_perf/jsx-no-jsx-as-prop": "perf: 107 findings to fix first (ESO-309)",
  "react_perf/jsx-no-new-array-as-prop": "perf: 198 findings to fix first (ESO-309)",
  "react_perf/jsx-no-new-function-as-prop": "perf: 1,272 findings to fix first (ESO-309)",
  "react_perf/jsx-no-new-object-as-prop": "perf: 174 findings to fix first (ESO-309)",
  "typescript/array-type": "style: 7 findings, written the other way here (layout is bun fmt's)",
  "typescript/await-thenable": "correctness: 82 findings to fix first (ESO-309)",
  "typescript/class-methods-use-this":
    "96 findings, reported as eslint/class-methods-use-this, which is off for them",
  "typescript/consistent-indexed-object-style":
    "style: 45 findings, written the other way here (layout is bun fmt's)",
  "typescript/consistent-return": "suspicious: 115 findings to fix first (ESO-309)",
  "typescript/consistent-type-definitions":
    "style: 26 findings, written the other way here (layout is bun fmt's)",
  "typescript/consistent-type-exports":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/consistent-type-imports":
    "style: 20 findings, written the other way here (layout is bun fmt's)",
  "typescript/default-param-last":
    "5 findings, reported as eslint/default-param-last, which is off for them",
  "typescript/dot-notation":
    "style: 429 findings, written the other way here (layout is bun fmt's)",
  "typescript/explicit-function-return-type":
    "restriction: 6,123 findings, a ban on what the desktop uses on purpose",
  "typescript/explicit-member-accessibility":
    "restriction: 1,477 findings, a ban on what the desktop uses on purpose",
  "typescript/explicit-module-boundary-types":
    "restriction: 1,211 findings, a ban on what the desktop uses on purpose",
  "typescript/init-declarations":
    "180 findings, reported as eslint/init-declarations, which is off for them",
  "typescript/max-params": "200 findings, reported as eslint/max-params, which is off for them",
  "typescript/member-ordering": "481 findings, written the other way here",
  "typescript/method-signature-style":
    "style: 909 findings, written the other way here (layout is bun fmt's)",
  "typescript/naming-convention": "10,184 findings, written the other way here",
  "typescript/no-array-delete":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-base-to-string": "correctness: 32 findings to fix first (ESO-309)",
  "typescript/no-confusing-void-expression":
    "pedantic: 3,970 findings, stricter than the desktop's style",
  "typescript/no-deprecated": "pedantic: 46 findings, stricter than the desktop's style",
  "typescript/no-duplicate-type-constituents": "correctness: 1 findings to fix first (ESO-309)",
  "typescript/no-empty-function":
    "232 findings, reported as eslint/no-empty-function, which is off for them",
  "typescript/no-floating-promises": "correctness: 41 findings to fix first (ESO-309)",
  "typescript/no-for-in-array":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-generated-empty-object-type": "suspicious: 3 findings to fix first (ESO-309)",
  "typescript/no-implied-eval": "correctness: 1 findings to fix first (ESO-309)",
  "typescript/no-import-type-side-effects":
    "restriction: 8 findings, a ban on what the desktop uses on purpose",
  "typescript/no-magic-numbers":
    "14,680 findings, reported as eslint/no-magic-numbers, which is off for them",
  "typescript/no-meaningless-void-operator": "correctness: 2 findings to fix first (ESO-309)",
  "typescript/no-misused-promises": "pedantic: 7 findings, stricter than the desktop's style",
  "typescript/no-misused-spread": "correctness: 17 findings to fix first (ESO-309)",
  "typescript/no-mixed-enums":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-redundant-type-constituents": "correctness: 2 findings to fix first (ESO-309)",
  "typescript/no-shadow": "129 findings, reported as eslint/no-shadow, which is off for them",
  "typescript/no-unnecessary-boolean-literal-compare":
    "suspicious: 9 findings to fix first (ESO-309)",
  "typescript/no-unnecessary-condition": "nursery: 220 findings, a rule still settling",
  "typescript/no-unnecessary-qualifier":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-unnecessary-template-expression":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-unnecessary-type-arguments": "suspicious: 4 findings to fix first (ESO-309)",
  "typescript/no-unnecessary-type-conversion": "suspicious: 3 findings to fix first (ESO-309)",
  "typescript/no-unnecessary-type-parameters": "suspicious: 2 findings to fix first (ESO-309)",
  "typescript/no-unsafe-enum-assignment":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-unsafe-enum-comparison":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-unsafe-unary-minus":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/no-use-before-define":
    "2,279 findings, reported as eslint/no-use-before-define, which is off for them",
  "typescript/no-useless-default-assignment": "correctness: 1 findings to fix first (ESO-309)",
  "typescript/non-nullable-type-assertion-style":
    "restriction: 152 findings, a ban on what the desktop uses on purpose",
  "typescript/only-throw-error": "pedantic: 1 findings, stricter than the desktop's style",
  "typescript/parameter-properties":
    "style: 125 findings, written the other way here (layout is bun fmt's)",
  "typescript/prefer-destructuring":
    "type-aware: the rules that need types cost about a second together",
  "typescript/prefer-find":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/prefer-includes": "pedantic: 18 findings, stricter than the desktop's style",
  "typescript/prefer-nullish-coalescing":
    "pedantic: 150 findings, stricter than the desktop's style",
  "typescript/prefer-optional-chain": "nursery: 31 findings, a rule still settling",
  "typescript/prefer-promise-reject-errors":
    "pedantic: 3 findings, stricter than the desktop's style",
  "typescript/prefer-readonly":
    "style: 10 findings, written the other way here (layout is bun fmt's)",
  "typescript/prefer-readonly-parameter-types":
    "pedantic: 11,271 findings, stricter than the desktop's style",
  "typescript/prefer-reduce-type-parameter":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/prefer-regexp-exec":
    "style: 6 findings, written the other way here (layout is bun fmt's)",
  "typescript/prefer-return-this-type":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/prefer-string-starts-ends-with":
    "style: 13 findings, written the other way here (layout is bun fmt's)",
  "typescript/promise-function-async":
    "restriction: 858 findings, a ban on what the desktop uses on purpose",
  "typescript/related-getter-setter-pairs":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/require-array-sort-compare": "correctness: 5 findings to fix first (ESO-309)",
  "typescript/require-await": "pedantic: 949 findings, stricter than the desktop's style",
  "typescript/restrict-plus-operands":
    "type-aware: finds nothing today, but the rules that need types cost about a second together",
  "typescript/restrict-template-expressions": "correctness: 4 findings to fix first (ESO-309)",
  "typescript/return-await": "pedantic: 9 findings, stricter than the desktop's style",
  "typescript/strict-boolean-expressions":
    "pedantic: 2,386 findings, stricter than the desktop's style",
  "typescript/strict-void-return": "pedantic: 541 findings, stricter than the desktop's style",
  "typescript/unbound-method": "correctness: 688 findings to fix first (ESO-309)",
  "typescript/use-unknown-in-catch-callback-variable":
    "restriction: 6 findings, a ban on what the desktop uses on purpose",
  "unicorn/catch-error-name":
    "style: 14 findings, written the other way here (layout is bun fmt's)",
  "unicorn/consistent-existence-index-check":
    "style: 35 findings, written the other way here (layout is bun fmt's)",
  "unicorn/consistent-function-scoping": "suspicious: 494 findings to fix first (ESO-309)",
  "unicorn/custom-error-definition":
    "style: 34 findings, written the other way here (layout is bun fmt's)",
  "unicorn/error-message": "style: 1 findings, written the other way here (layout is bun fmt's)",
  "unicorn/escape-case": "pedantic: 12 findings, stricter than the desktop's style",
  "unicorn/explicit-length-check": "pedantic: 207 findings, stricter than the desktop's style",
  "unicorn/filename-case": "style: 284 findings, written the other way here (layout is bun fmt's)",
  "unicorn/import-style": "restriction: 180 findings, a ban on what the desktop uses on purpose",
  "unicorn/max-nested-calls":
    "style: 151 findings, written the other way here (layout is bun fmt's)",
  "unicorn/new-for-builtins": "pedantic: 5 findings, stricter than the desktop's style",
  "unicorn/no-array-callback-reference":
    "pedantic: 171 findings, stricter than the desktop's style",
  "unicorn/no-array-for-each":
    "restriction: 57 findings, a ban on what the desktop uses on purpose",
  "unicorn/no-array-method-this-argument":
    "style: 3 findings, written the other way here (layout is bun fmt's)",
  "unicorn/no-array-reduce": "restriction: 12 findings, a ban on what the desktop uses on purpose",
  "unicorn/no-array-reverse": "suspicious: 16 findings to fix first (ESO-309)",
  "unicorn/no-array-sort": "suspicious: 183 findings to fix first (ESO-309)",
  "unicorn/no-await-expression-member":
    "style: 299 findings, written the other way here (layout is bun fmt's)",
  "unicorn/no-hex-escape": "pedantic: 3 findings, stricter than the desktop's style",
  "unicorn/no-immediate-mutation": "pedantic: 5 findings, stricter than the desktop's style",
  "unicorn/no-lonely-if": "pedantic: 3 findings, stricter than the desktop's style",
  "unicorn/no-negated-condition": "pedantic: 74 findings, stricter than the desktop's style",
  "unicorn/no-nested-ternary":
    "style: 317 findings, written the other way here (layout is bun fmt's)",
  "unicorn/no-new-array": "correctness: 2 findings to fix first (ESO-309)",
  "unicorn/no-null": "style: 6,010 findings, written the other way here (layout is bun fmt's)",
  "unicorn/no-object-as-default-parameter":
    "pedantic: 2 findings, stricter than the desktop's style",
  "unicorn/no-process-exit": "restriction: 1 findings, a ban on what the desktop uses on purpose",
  "unicorn/no-thenable": "correctness: 2 findings to fix first (ESO-309)",
  "unicorn/no-unnecessary-array-splice-count":
    "pedantic: 1 findings, stricter than the desktop's style",
  "unicorn/no-unreadable-array-destructuring":
    "style: 6 findings, written the other way here (layout is bun fmt's)",
  "unicorn/no-useless-collection-argument":
    "style: 6 findings, written the other way here (layout is bun fmt's)",
  "unicorn/no-useless-promise-resolve-reject":
    "pedantic: 3 findings, stricter than the desktop's style",
  "unicorn/no-useless-spread": "correctness: 20 findings to fix first (ESO-309)",
  "unicorn/no-useless-switch-case": "pedantic: 1 findings, stricter than the desktop's style",
  "unicorn/no-useless-undefined": "pedantic: 702 findings, stricter than the desktop's style",
  "unicorn/number-literal-case":
    "style: 48 findings, written the other way here (layout is bun fmt's)",
  "unicorn/numeric-separators-style":
    "style: 784 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-add-event-listener": "suspicious: 27 findings to fix first (ESO-309)",
  "unicorn/prefer-array-find": "perf: 31 findings to fix first (ESO-309)",
  "unicorn/prefer-array-flat-map": "perf: 2 findings to fix first (ESO-309)",
  "unicorn/prefer-array-index-of":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-at": "pedantic: 8 findings, stricter than the desktop's style",
  "unicorn/prefer-blob-reading-methods": "pedantic: 1 findings, stricter than the desktop's style",
  "unicorn/prefer-code-point": "pedantic: 23 findings, stricter than the desktop's style",
  "unicorn/prefer-date-now": "pedantic: 5 findings, stricter than the desktop's style",
  "unicorn/prefer-dom-node-append": "pedantic: 6 findings, stricter than the desktop's style",
  "unicorn/prefer-dom-node-dataset": "pedantic: 96 findings, stricter than the desktop's style",
  "unicorn/prefer-event-target": "pedantic: 9 findings, stricter than the desktop's style",
  "unicorn/prefer-export-from":
    "style: 35 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-global-this":
    "style: 499 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-import-meta-properties":
    "pedantic: 9 findings, stricter than the desktop's style",
  "unicorn/prefer-logical-operator-over-ternary":
    "style: 3 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-math-trunc": "pedantic: 5 findings, stricter than the desktop's style",
  "unicorn/prefer-module": "restriction: 67 findings, a ban on what the desktop uses on purpose",
  "unicorn/prefer-native-coercion-functions":
    "pedantic: 2 findings, stricter than the desktop's style",
  "unicorn/prefer-number-coercion": "pedantic: 18 findings, stricter than the desktop's style",
  "unicorn/prefer-number-properties":
    "restriction: 18 findings, a ban on what the desktop uses on purpose",
  "unicorn/prefer-query-selector": "pedantic: 22 findings, stricter than the desktop's style",
  "unicorn/prefer-response-static-json":
    "style: 7 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-set-has": "perf: 14 findings to fix first (ESO-309)",
  "unicorn/prefer-single-call": "pedantic: 3 findings, stricter than the desktop's style",
  "unicorn/prefer-spread": "style: 22 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-string-raw":
    "style: 38 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-string-replace-all": "pedantic: 149 findings, stricter than the desktop's style",
  "unicorn/prefer-string-starts-ends-with":
    "13 findings, reported as typescript/prefer-string-starts-ends-with, which is off for them",
  "unicorn/prefer-structured-clone":
    "style: 1 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-ternary": "style: 6 findings, written the other way here (layout is bun fmt's)",
  "unicorn/prefer-top-level-await": "pedantic: 1 findings, stricter than the desktop's style",
  "unicorn/relative-url-style":
    "style: 3 findings, written the other way here (layout is bun fmt's)",
  "unicorn/require-array-join-separator":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "unicorn/require-module-specifiers": "suspicious: 2 findings to fix first (ESO-309)",
  "unicorn/require-post-message-target-origin": "suspicious: 5 findings to fix first (ESO-309)",
  "unicorn/switch-case-braces":
    "style: 341 findings, written the other way here (layout is bun fmt's)",
  "vitest/consistent-test-it":
    "style: 1,174 findings, written the other way here (layout is bun fmt's)",
  "vitest/expect-expect": "correctness: 20 findings to fix first (ESO-309)",
  "vitest/max-expects": "style: 1,043 findings, written the other way here (layout is bun fmt's)",
  "vitest/no-commented-out-tests": "suspicious: 3 findings to fix first (ESO-309)",
  "vitest/no-conditional-expect": "correctness: 44 findings to fix first (ESO-309)",
  "vitest/no-conditional-in-test": "pedantic: 720 findings, stricter than the desktop's style",
  "vitest/no-duplicate-hooks":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "vitest/no-hooks": "style: 525 findings, written the other way here (layout is bun fmt's)",
  "vitest/no-importing-vitest-globals":
    "style: 665 findings, written the other way here (layout is bun fmt's)",
  "vitest/no-standalone-expect": "correctness: 2 findings to fix first (ESO-309)",
  "vitest/padding-around-after-all-blocks":
    "style: 4 findings, written the other way here (layout is bun fmt's)",
  "vitest/padding-around-test-blocks":
    "style: 62 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-called-once":
    "style: 46 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-called-times":
    "style: 46 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-called-with":
    "style: 13 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-describe-function-title":
    "style: 9 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-each": "style: 15 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-expect-assertions":
    "style: 5,499 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-expect-resolves":
    "style: 1,263 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-expect-type-of":
    "style: 3 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-hooks-in-order":
    "style: 1 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-hooks-on-top":
    "style: 2 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-import-in-mock":
    "style: 48 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-lowercase-title":
    "style: 469 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-mock-return-shorthand":
    "style: 15 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-spy-on": "style: 4 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-strict-boolean-matchers":
    "style: 58 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-strict-equal":
    "style: 3,207 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-to-be": "style: 3 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-to-be-falsy":
    "style: 463 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-to-be-truthy":
    "style: 510 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-to-have-been-called-times":
    "style: 3 findings, written the other way here (layout is bun fmt's)",
  "vitest/prefer-to-have-length":
    "style: 29 findings, written the other way here (layout is bun fmt's)",
  "vitest/require-hook": "style: 86 findings, written the other way here (layout is bun fmt's)",
  "vitest/require-mock-type-parameters": "correctness: 249 findings to fix first (ESO-309)",
  "vitest/require-test-timeout":
    "restriction: 5,471 findings, a ban on what the desktop uses on purpose",
  "vitest/require-to-throw-message": "correctness: 39 findings to fix first (ESO-309)",
  "vitest/require-top-level-describe":
    "style: 1,462 findings, written the other way here (layout is bun fmt's)",
  "vitest/valid-expect": "correctness: 84 findings to fix first (ESO-309)",
  "vitest/valid-title": "correctness: 1 findings to fix first (ESO-309)",
};
