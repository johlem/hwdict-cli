# Contributing to hwdict-cli

Thanks for your interest! Bug reports, ideas, documentation fixes and code are all welcome.

## Reporting a bug or suggesting an idea

Open an [issue](https://github.com/johlem/hwdict-cli/issues). For a bug, say what you did, what you expected
and what happened, with your version and system. Use made-up data in your examples.

For a security problem, follow [SECURITY.md](SECURITY.md) instead.

## Changing the code

You need Python 3.10 or later, and nothing else.

```sh
git clone https://github.com/johlem/hwdict-cli && cd hwdict-cli
python3 -m unittest discover -s tests
```

For a large change, open an issue first so we can agree on the direction. Then send a pull request that:

- does one thing, and explains why;
- adds or updates a test when the behaviour changes;
- updates the README when the usage changes.

## Project principles

- **No dependency.** Only the Python standard library.
- **Never guess.** Show what a registry says, with its source; "not checked" is not "not found".
- **Offline first.** Only `run update` may use the network.
- **No real data.** No personal data, secrets or client information in code, tests or examples.

## Licence of contributions

hwdict-cli is under the [Apache License 2.0](LICENSE). Unless you state otherwise, what you submit is
contributed under the same licence (section 5), and you keep the copyright on your work. Only submit work
that you have the right to share.
