# Connecting Daily Launcher

The agent starts a Daily Launcher mode by running a command such as:

```
node "P:\Personal project\daily-launcher\launcher.js" --mode Work
```

Daily Launcher's terminal version (`launcher.js`) normally shows a menu. Add a
`--mode` option so it can run one mode straight away, with no menu.

## The change to `launcher.js`

**1.** Add this function above `async function main()`:

```js
// Run one mode by name, no menu: node launcher.js --mode Work [--choice "Counter-Strike 2"]
async function runNamedMode(modeName, choiceName) {
  const { registry } = engine.loadActions();
  const config = engine.readConfig();
  const byName = (list, name) => (list || []).find((x) => x.label.toLowerCase() === String(name).toLowerCase());

  const mode = byName(config.modes, modeName);
  if (!mode) {
    console.error(`No mode called "${modeName}". Modes: ${(config.modes || []).map((m) => m.label).join(', ')}`);
    process.exit(1);
  }
  const choice = choiceName ? byName(mode.choices, choiceName) : null;
  if (mode.choices && !choice) {
    console.error(`"${mode.label}" needs --choice. Options: ${mode.choices.map((c) => c.label).join(', ')}`);
    process.exit(1);
  }
  const ok = await engine.runMode({ config, registry, mode, choice, preview: PREVIEW, onEvent: printEvent });
  process.exit(ok ? 0 : 1);
}
```

**2.** In `main()`, add a branch before the final `else`:

```js
  } else if (args.includes('--mode')) {
    const value = (flag) => (args.includes(flag) ? args[args.indexOf(flag) + 1] : null);
    await runNamedMode(value('--mode'), value('--choice'));
  } else {
    await menu();
  }
```

**3.** Test it from the Daily Launcher folder:

```powershell
node launcher.js --mode Work --dry-run     # shows the steps without opening anything
node launcher.js --mode Work               # really runs it
```

Then put the full command in the agent's `config.local.yaml` under `modes:`.
