# Test fixtures for the capture converter (`lib/protocol/namb.dart`)

| File | Source | License |
|---|---|---|
| `a2_lite_only.nam` | `example_models/A2.nam` from [NeuralAmpModelerCore](https://github.com/sdatkinson/NeuralAmpModelerCore), with only its first (A2-Lite) submodel kept. The converter reads nothing else at its smallest size. | MIT, Copyright (c) 2023 Steven Atkinson |
| `wavenet_small.nam` | `example_models/wavenet.nam` from NeuralAmpModelerCore: a small WaveNet that isn't A2-Lite | MIT, Copyright (c) 2023 Steven Atkinson |
| `a2lite.namb` | `weights/a2lite.namb` from [nam-a2-engine](https://github.com/tone-3000/nam-a2-engine): `A2.nam` converted by TONE3000's own nam2namb | MIT, Copyright (c) 2026 TONE3000 |
