# Third-Party Notices

Pathyderm is licensed under the Apache License 2.0 (see `LICENSE`). Parts of
this codebase are adapted from the MIT-licensed open-source projects below.
Their copyright and permission notices are reproduced here as required by
the MIT License.

## PathRAG (BUPT-GAMMA)

- Project: https://github.com/BUPT-GAMMA/PathRAG
- Paper: Chen, B. et al. "PathRAG: Pruning Graph-based Retrieval Augmented
  Generation with Relational Paths" (2025), arXiv:2502.14902
- License: MIT (declared in the upstream README; the upstream repository
  does not ship a standalone LICENSE file as of 2026-12-05)
- Adapted in Pathyderm: path-based retrieval with flow-based pruning —
  `src/pathyderm/retrieval/graph_utils.py`,
  `src/pathyderm/retrieval/local_search.py`,
  `src/pathyderm/retrieval/global_search.py`,
  `src/pathyderm/retrieval/context_builder.py`,
  `src/pathyderm/ingestion/extraction.py`,
  `src/pathyderm/pipelines/naive_rag.py`,
  `src/pathyderm/pipelines/legacy_adapter.py`,
  `src/pathyderm/streaming/stream.py`

MIT License

Copyright (c) 2025 The PathRAG authors (BUPT-GAMMA)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## LightRAG (HKUDS)

- Project: https://github.com/HKUDS/LightRAG
- License: MIT (LICENSE file in the upstream repository)
- Adapted in Pathyderm: entity/relationship extraction prompts and
  delimiters in `src/pathyderm/lib/prompts.py`

MIT License

Copyright (c) 2025 LightRAG Team

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## nano-graphrag (gusye1234)

- Project: https://github.com/gusye1234/nano-graphrag
- License: MIT (LICENSE file in the upstream repository)
- Adapted in Pathyderm: extraction prompt structure and delimiters in
  `src/pathyderm/lib/prompts.py`

MIT License

Copyright (c) 2024 Gustavo Ye

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
