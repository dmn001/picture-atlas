# Picture Atlas

[![CI](https://github.com/dmn001/picture-atlas/actions/workflows/ci.yml/badge.svg)](https://github.com/dmn001/picture-atlas/actions/workflows/ci.yml)
[![Website](https://img.shields.io/badge/website-pictureatlas.org-2563eb)](https://pictureatlas.org)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-0369a1)](LICENSE)
[![MapLibre GL JS](https://img.shields.io/badge/MapLibre_GL_JS-396CB2?logo=maplibre&logoColor=white)](https://maplibre.org/)
[![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![JavaScript](https://img.shields.io/badge/JavaScript-1f2937?logo=javascript&logoColor=F7DF1E)](static/app.js)

[![Picture Atlas: 54,000+ landmarks on an interactive photo map](docs/banner.jpg)](https://pictureatlas.org)

**An interactive world landmarks atlas full of photos, right in your browser.**

Explore 54,000+ landmarks across 236 countries and territories in 2D, 3D, or globe view - with photos pinned to the map, a chronological timeline from 3500 BC to 2036, country and region cards, curated collections, and quizzes. Free and open source.

**Website:** https://pictureatlas.org

> **Best on a large screen.** Picture Atlas works on tablets and phones, but on a computer the map fills with photos and side-by-side cards.

## Example

[![Lower Manhattan side by side: Google Maps shows streets and businesses, Picture Atlas shows landmarks with their photos](docs/manhattan.jpg)](https://pictureatlas.org/#world/united-states-of-america?at=40.72285,-74.00473,13&map=topo&view=1)

<sub>The same part of New York on both maps. [Who took the photos](docs/manhattan-photos.md)</sub>

## Highlights

- **Photos on the map.** The best-known places in view show their photo, on the map or around its edge, with a line to the exact spot. More places appear as you zoom in.
- **Play history.** Watch the landmarks of the world, a country or a region appear in the order in which they were built, from 3500 BC to today, and on to what is being built now.
- **Collections.** 36 lists, such as the tallest skyscrapers, the deepest lakes, castles, abandoned towns, and the buildings of Gaudí. Each has an address of its own to share.
- **New.** Some 250 places that opened this year or last year, such as the Grand Egyptian Museum.
- **Future.** About 400 places that are being built now, such as Jeddah Tower and High Speed 2, and when each should be ready. Railways and tunnels show their whole route.
- **Country & region cards.** Flag or coat of arms, capital, population, area, introduction and best-known landmarks for every country and 601 states, counties and provinces - plus national anthems for countries.
- **Quiz.** Find countries, capitals, regions or landmarks on the map, and score by how close you were.
- **Regions.** The USA, the UK and 15 other countries, such as Japan and Italy, by state, county or province.
- **Las Vegas Strip.** Its hotels and sights from 1941 to 2028, building by building.
- **Today's landmark.** A different one for each day of the year, with what happened there on that date.
- **Ways to wander.** A guided tour of the top 10, or of a whole collection, and a button that flies to a surprise.
- **Styles & architects.** Filter or search by architectural style and architect - such as Art Deco, Gothic, or Christopher Wren - or click any architect or style on a landmark card.
- **2D, 3D and a globe,** with dark, light, topographic and satellite maps.
- **Yours to keep and share.** Save favorite places, countries and regions in your browser and export them, or copy a link to exactly what you see. Landmark, country, region and collection links show rich previews where you share them.

## Run it yourself

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000. No API keys are needed. To run the tests:

```bash
python -m unittest discover -s tests
```

The map itself is `static/app.js`, with [MapLibre GL JS](https://maplibre.org/). `app.py` serves the page and the data, and [pipeline/README.md](pipeline/README.md) explains how the data is built.

## Data and credits

- **Landmarks:** [Wikidata](https://www.wikidata.org/) (CC0) and [Wikipedia](https://www.wikipedia.org/) (CC BY-SA 4.0)
- **Photos, flags and anthems:** [Wikimedia Commons](https://commons.wikimedia.org/) and Wikipedia. The cards name the author and license of photos and recordings
- **Map:** [OpenFreeMap](https://openfreemap.org/), [OpenMapTiles](https://www.openmaptiles.org/) and [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. Terrain from AWS Terrain Tiles, satellite images from Esri
- **Routes of future railways, roads and tunnels:** © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. `static/routes.json` is under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/)
- **Borders:** [Natural Earth](https://www.naturalearthdata.com/) (public domain), [Global LSIB Polygons](https://data.humdata.org/dataset/global-lsib-polygons-detailed) of the US Department of State for 51 small countries and territories (public domain), and [geoBoundaries](https://www.geoboundaries.org/) for Gibraltar (CC BY 4.0, simplified)
- **UK counties:** `evansd/uk-ceremonial-counties` and `martinjc/UK-GeoJSON`, under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). *Contains OS data © Crown copyright and database right.*
- **Population:** [World Bank](https://data.worldbank.org/indicator/SP.POP.TOTL) (CC BY 4.0)

Disputed areas follow the position of the United Nations and most countries, and are marked on the map.

## License

[GNU Affero General Public License v3.0](LICENSE)
