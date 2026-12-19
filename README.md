# Bohrium AI Product Weekly Contest — ZZU Station (Period 1) · 10 Agent Skills

Complete Harbor Skill submissions for all 10 scientific reading & academic writing challenges of the **Bohrium AI Product Weekly Contest (ZZU Station • Period 1)**, designed for the official DeepSeek Harness evaluation runtime (`/skills/weekly-skill`, 64 requests / 900s / 16384 tokens).

## Repository Structure

Each challenge folder contains:
- `REQUIREMENTS.md` — Original competition specification (unmodified).
- `submission/` — Pure UTF-8 Harbor Skill package mirroring `/app/submission/` (`SKILL.md`, modular pure-Python CLI scripts, JSON schemas, domain references, illustrative examples, and `GITHUB_URL.txt` for reading challenges 01–05). Strictly `<= 50` files, `<= 500 KB` per file, `<= 2 MB` total, zero binaries, zero symlinks.
- `tests/test_skill.py` — Standalone automated end-to-end, fault-injection, edge-case, and Harbor compliance test suite.

## Challenges Overview (01–10)

| # | Challenge | Skill Name | Submission Directory | Entry File | Verification |
| --- | --- | --- | --- | --- | --- |
| 01 | 阅读01｜文献文档解析 (Literature Document Parsing) | `literature-document-parsing` | [01_阅读01_文献文档解析/submission](./01_%E9%98%85%E8%AF%BB01_%E6%96%87%E7%8C%AE%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90/submission) | [SKILL.md](./01_%E9%98%85%E8%AF%BB01_%E6%96%87%E7%8C%AE%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90/submission/SKILL.md) | [test_skill.py](./01_%E9%98%85%E8%AF%BB01_%E6%96%87%E7%8C%AE%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90/tests/test_skill.py) |
| 02 | 阅读03｜文献翻译 (Literature Translation) | `literature-translation` | [02_阅读03_文献翻译/submission](./02_%E9%98%85%E8%AF%BB03_%E6%96%87%E7%8C%AE%E7%BF%BB%E8%AF%91/submission) | [SKILL.md](./02_%E9%98%85%E8%AF%BB03_%E6%96%87%E7%8C%AE%E7%BF%BB%E8%AF%91/submission/SKILL.md) | [test_skill.py](./02_%E9%98%85%E8%AF%BB03_%E6%96%87%E7%8C%AE%E7%BF%BB%E8%AF%91/tests/test_skill.py) |
| 03 | 阅读10｜文献总结与结构化笔记 (Literature Summarization & Structured Note-taking) | `literature-structured-notes` | [03_阅读10_文献总结与结构化笔记/submission](./03_%E9%98%85%E8%AF%BB10_%E6%96%87%E7%8C%AE%E6%80%BB%E7%BB%93%E4%B8%8E%E7%BB%93%E6%9E%84%E5%8C%96%E7%AC%94%E8%AE%B0/submission) | [SKILL.md](./03_%E9%98%85%E8%AF%BB10_%E6%96%87%E7%8C%AE%E6%80%BB%E7%BB%93%E4%B8%8E%E7%BB%93%E6%9E%84%E5%8C%96%E7%AC%94%E8%AE%B0/submission/SKILL.md) | [test_skill.py](./03_%E9%98%85%E8%AF%BB10_%E6%96%87%E7%8C%AE%E6%80%BB%E7%BB%93%E4%B8%8E%E7%BB%93%E6%9E%84%E5%8C%96%E7%AC%94%E8%AE%B0/tests/test_skill.py) |
| 04 | 阅读14｜Nanopublication | `nanopublication-builder` | [04_阅读14_Nanopublication/submission](./04_%E9%98%85%E8%AF%BB14_Nanopublication/submission) | [SKILL.md](./04_%E9%98%85%E8%AF%BB14_Nanopublication/submission/SKILL.md) | [test_skill.py](./04_%E9%98%85%E8%AF%BB14_Nanopublication/tests/test_skill.py) |
| 05 | 阅读15｜文献知识图谱构建 (Literature Knowledge Graph Construction) | `literature-knowledge-graph` | [05_阅读15_文献知识图谱构建/submission](./05_%E9%98%85%E8%AF%BB15_%E6%96%87%E7%8C%AE%E7%9F%A5%E8%AF%86%E5%9B%BE%E8%B0%B1%E6%9E%84%E5%BB%BA/submission) | [SKILL.md](./05_%E9%98%85%E8%AF%BB15_%E6%96%87%E7%8C%AE%E7%9F%A5%E8%AF%86%E5%9B%BE%E8%B0%B1%E6%9E%84%E5%BB%BA/submission/SKILL.md) | [test_skill.py](./05_%E9%98%85%E8%AF%BB15_%E6%96%87%E7%8C%AE%E7%9F%A5%E8%AF%86%E5%9B%BE%E8%B0%B1%E6%9E%84%E5%BB%BA/tests/test_skill.py) |
| 06 | 写作02｜学术语言润色 (Academic Language Polishing) | `academic-language-polishing` | [06_写作02_学术语言润色/submission](./06_%E5%86%99%E4%BD%9C02_%E5%AD%A6%E6%9C%AF%E8%AF%AD%E8%A8%80%E6%B6%A6%E8%89%B2/submission) | [SKILL.md](./06_%E5%86%99%E4%BD%9C02_%E5%AD%A6%E6%9C%AF%E8%AF%AD%E8%A8%80%E6%B6%A6%E8%89%B2/submission/SKILL.md) | [test_skill.py](./06_%E5%86%99%E4%BD%9C02_%E5%AD%A6%E6%9C%AF%E8%AF%AD%E8%A8%80%E6%B6%A6%E8%89%B2/tests/test_skill.py) |
| 07 | 写作04｜参考文献与引用管理 (Reference & Citation Management) | `reference-citation-management` | [07_写作04_参考文献与引用管理/submission](./07_%E5%86%99%E4%BD%9C04_%E5%8F%82%E8%80%83%E6%96%87%E7%8C%AE%E4%B8%8E%E5%BC%95%E7%94%A8%E7%AE%A1%E7%90%86/submission) | [SKILL.md](./07_%E5%86%99%E4%BD%9C04_%E5%8F%82%E8%80%83%E6%96%87%E7%8C%AE%E4%B8%8E%E5%BC%95%E7%94%A8%E7%AE%A1%E7%90%86/submission/SKILL.md) | [test_skill.py](./07_%E5%86%99%E4%BD%9C04_%E5%8F%82%E8%80%83%E6%96%87%E7%8C%AE%E4%B8%8E%E5%BC%95%E7%94%A8%E7%AE%A1%E7%90%86/tests/test_skill.py) |
| 08 | 写作08｜引言与相关工作写作 (Introduction & Related Work) | `intro-related-work-writer` | [08_写作08_引言与相关工作写作/submission](./08_%E5%86%99%E4%BD%9C08_%E5%BC%95%E8%A8%80%E4%B8%8E%E7%9B%B8%E5%85%B3%E5%B7%A5%E4%BD%9C%E5%86%99%E4%BD%9C/submission) | [SKILL.md](./08_%E5%86%99%E4%BD%9C08_%E5%BC%95%E8%A8%80%E4%B8%8E%E7%9B%B8%E5%85%B3%E5%B7%A5%E4%BD%9C%E5%86%99%E4%BD%9C/submission/SKILL.md) | [test_skill.py](./08_%E5%86%99%E4%BD%9C08_%E5%BC%95%E8%A8%80%E4%B8%8E%E7%9B%B8%E5%85%B3%E5%B7%A5%E4%BD%9C%E5%86%99%E4%BD%9C/tests/test_skill.py) |
| 09 | 写作09｜方法与实验章节写作 (Methods & Experiments Sections) | `methods-experiments-writer` | [09_写作09_方法与实验章节写作/submission](./09_%E5%86%99%E4%BD%9C09_%E6%96%B9%E6%B3%95%E4%B8%8E%E5%AE%9E%E9%AA%8C%E7%AB%A0%E8%8A%82%E5%86%99%E4%BD%9C/submission) | [SKILL.md](./09_%E5%86%99%E4%BD%9C09_%E6%96%B9%E6%B3%95%E4%B8%8E%E5%AE%9E%E9%AA%8C%E7%AB%A0%E8%8A%82%E5%86%99%E4%BD%9C/submission/SKILL.md) | [test_skill.py](./09_%E5%86%99%E4%BD%9C09_%E6%96%B9%E6%B3%95%E4%B8%8E%E5%AE%9E%E9%AA%8C%E7%AB%A0%E8%8A%82%E5%86%99%E4%BD%9C/tests/test_skill.py) |
| 10 | 写作13｜LaTeX 写作与编译 (LaTeX Writing & Compilation) | `latex-writing-compilation` | [10_写作13_LaTeX写作与编译/submission](./10_%E5%86%99%E4%BD%9C13_LaTeX%E5%86%99%E4%BD%9C%E4%B8%8E%E7%BC%96%E8%AF%91/submission) | [SKILL.md](./10_%E5%86%99%E4%BD%9C13_LaTeX%E5%86%99%E4%BD%9C%E4%B8%8E%E7%BC%96%E8%AF%91/submission/SKILL.md) | [test_skill.py](./10_%E5%86%99%E4%BD%9C13_LaTeX%E5%86%99%E4%BD%9C%E4%B8%8E%E7%BC%96%E8%AF%91/tests/test_skill.py) |

## Additional challenge-package collection

The [`challenges/`](./challenges/) directory contains the 88 challenge folders copied from a separate local workspace at the owner's request. See its [index](./challenges/README.md) for scope and provenance caveats. These folders are local artifacts with mixed readiness; a local helper or synthetic test pass is not an official case run, platform-compatible submission, or score. Individual packages document their blockers and validation limits.

## Running Automated Verification Locally

```bash
PYTHONDONTWRITEBYTECODE=1 python -B <challenge_dir>/tests/test_skill.py
```
