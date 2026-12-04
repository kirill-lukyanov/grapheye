# Vendored JS libraries (offline)

The files in this directory were downloaded from unpkg and are served by
GraphEye directly — the app does not need internet access to work.

| File | Package | Version | Source |
|---|---|---|---|
| `three.min.js` | three | 0.160.0 | https://unpkg.com/three@0.160.0/build/three.min.js |
| `three-spritetext.min.js` | three-spritetext | 1.8.0 | https://unpkg.com/three-spritetext@1.8.0/dist/three-spritetext.min.js |
| `3d-force-graph.min.js` | 3d-force-graph | 1.73.2 | https://unpkg.com/3d-force-graph@1.73.2/dist/3d-force-graph.min.js |
| `force-graph.min.js` | force-graph | 1.51.4 | https://unpkg.com/force-graph@1.51.4/dist/force-graph.min.js |
| `d3/d3-quadtree.min.js` | d3-quadtree | 3.0.1 | https://unpkg.com/d3-quadtree@3.0.1/dist/d3-quadtree.min.js |
| `d3/d3-dispatch.min.js` | d3-dispatch | 3.0.1 | https://unpkg.com/d3-dispatch@3.0.1/dist/d3-dispatch.min.js |
| `d3/d3-timer.min.js` | d3-timer | 3.0.1 | https://unpkg.com/d3-timer@3.0.1/dist/d3-timer.min.js |
| `d3/d3-force.min.js` | d3-force | 3.0.0 | https://unpkg.com/d3-force@3.0.0/dist/d3-force.min.js |

## Licenses (all MIT; notices must be preserved)

Do not remove the banners in the `.min.js` files.

- three — MIT, Copyright (c) 2010-2026 three.js authors.
  https://github.com/mrdoob/three.js/blob/dev/LICENSE
- three-spritetext — MIT, Copyright (c) 2018 Vasco Asturiano.
  https://github.com/vasturiano/three-spritetext/blob/master/LICENSE
- 3d-force-graph — MIT, Copyright (c) 2017 Vasco Asturiano.
  https://github.com/vasturiano/3d-force-graph/blob/master/LICENSE
- force-graph — MIT, Copyright (c) 2018 Vasco Asturiano.
  https://github.com/vasturiano/force-graph/blob/master/LICENSE
- d3-quadtree, d3-dispatch, d3-timer, d3-force — ISC, Copyright 2010-2021 Mike Bostock.
  https://github.com/d3/d3-force/blob/main/LICENSE (the copyright notice must be
  preserved; only `forceCollide` is used to separate nodes).

Full MIT text:

> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.

## Updating

```powershell
Invoke-WebRequest -Uri "https://unpkg.com/three@<ver>/build/three.min.js" -OutFile "grapheye/static/vendor/three.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/three-spritetext@<ver>/dist/three-spritetext.min.js" -OutFile "grapheye/static/vendor/three-spritetext.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/3d-force-graph@<ver>/dist/3d-force-graph.min.js" -OutFile "grapheye/static/vendor/3d-force-graph.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/force-graph@<ver>/dist/force-graph.min.js" -OutFile "grapheye/static/vendor/force-graph.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/d3-quadtree@<ver>/dist/d3-quadtree.min.js" -OutFile "grapheye/static/vendor/d3/d3-quadtree.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/d3-dispatch@<ver>/dist/d3-dispatch.min.js" -OutFile "grapheye/static/vendor/d3/d3-dispatch.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/d3-timer@<ver>/dist/d3-timer.min.js" -OutFile "grapheye/static/vendor/d3/d3-timer.min.js"
Invoke-WebRequest -Uri "https://unpkg.com/d3-force@<ver>/dist/d3-force.min.js" -OutFile "grapheye/static/vendor/d3/d3-force.min.js"
```

After updating, adjust the versions in the table above and in `docs/api.md`.
Note: the UMD build `build/three.min.js` is deprecated starting with three r150
(the file prints a console warning; it does not affect functionality); moving to
three r161+ will require migrating the frontend to ES modules.
