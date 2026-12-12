"""Create two small sample .docx files for trying the app.

Run from the project root:  python samples/create_samples.py
The files are hand-written test material, not real student work.
"""
from pathlib import Path

from docx import Document

HERE = Path(__file__).parent

# Hand-written original text. The first item is the heading, the rest are paragraphs.
ORIGINAL = [
    "Renewable Energy and the Future of Power",
    ("Solar power converts sunlight directly into electricity using photovoltaic cells. "
     "The cost of solar panels has dropped dramatically over the past decade. "
     "Wind turbines capture kinetic energy from moving air and turn it into electrical power. "
     "Offshore wind farms can produce more energy because winds are stronger and steadier at sea."),
    ("Energy storage is the main challenge for renewable systems. "
     "Batteries store surplus electricity so it can be used when the sun is not shining. "
     "Pumped hydroelectric storage remains the largest form of grid-scale storage in the world. "
     "Governments are investing heavily in research to develop cheaper and longer lasting batteries."),
    ("Fossil fuels still supply most of the world's energy today. "
     "Burning coal and oil releases carbon dioxide, which traps heat in the atmosphere. "
     "Reducing these emissions is essential to limit global warming."),
]

# Suspected text that deliberately contains: exact copies, reworded sentences, a loosely
# related sentence, and unrelated sentences, so every category can be demonstrated.
SUSPECT = [
    "Notes on Clean Power",
    # exact copies
    ("Solar power converts sunlight directly into electricity using photovoltaic cells. "
     "Wind turbines capture kinetic energy from moving air and turn it into electrical power. "
     # paraphrases
     "Over the last ten years the price of solar modules has fallen sharply. "
     "Out at sea, wind speeds are higher and more consistent, so offshore wind farms generate more electricity."),
    # paraphrase + topical but not copied
    ("Batteries hold extra electricity for the moments when there is no sunshine. "
     "Many countries are spending large sums on research into batteries that cost less and last longer. "
     "Wind and solar are often discussed together in policy debates."),
    # unrelated content
    ("The city library opened a new reading room for children last spring. "
     "Volunteers organise story hours every Saturday morning. "
     "Public transport in the area runs every fifteen minutes during weekdays."),
]


# Write the list of strings to a .docx file: first item = heading, the rest = paragraphs.
def build(path: Path, items) -> None:
    doc = Document()
    doc.add_heading(items[0], level=1)
    for text in items[1:]:
        doc.add_paragraph(text)
    doc.save(path)
    print("wrote", path)


if __name__ == "__main__":
    build(HERE / "original_sample.docx", ORIGINAL)
    build(HERE / "suspect_sample.docx", SUSPECT)
