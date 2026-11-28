import Button from "./ui/Button";
import Icon from "./ui/Icon";

const reviewAreas = [
  {
    title: "License number format",
    description:
      "The report can check an extracted FSSAI number's format. It does not verify a license with FSSAI.",
  },
  {
    title: "Label declarations",
    description:
      "The report inspects submitted text for required declaration fields and flags information that needs review.",
  },
  {
    title: "Ingredients and allergens",
    description:
      "Ingredient and allergen matches are based on the submitted label text and available evidence.",
  },
  {
    title: "Nutrition and date markings",
    description:
      "The report identifies nutrition-panel and date-marking observations when readable label text is available.",
  },
];

export default function FssaiGuide({ onAnalyze }) {
  return (
    <div className="stack stack--lg anim-rise">
      <section className="hero">
        <p className="eyebrow">Indian food label information</p>
        <h1 className="hero__title">FSSAI label review</h1>
        <p className="hero__lede">
          Learn what LabelLens can inspect on an Indian packaged-food label. Findings are
          informational and require checking against the package and current official requirements.
        </p>
        <div>
          <Button type="button" variant="primary" size="lg" onClick={onAnalyze}>
            <Icon name="scan" size={18} />
            <span>Analyze a food label</span>
          </Button>
        </div>
      </section>

      <section className="grid grid--auto" aria-label="FSSAI review areas">
        {reviewAreas.map((area, index) => (
          <article className="card card--pad-lg stack stack--xs" key={area.title}>
            <span className="chip chip--brand" style={{ width: "fit-content" }}>
              0{index + 1}
            </span>
            <h2 className="card__title" style={{ fontSize: "var(--step-1)" }}>
              {area.title}
            </h2>
            <p className="small muted">{area.description}</p>
          </article>
        ))}
      </section>

      <aside className="panel panel--warn stack stack--xs">
        <div className="row row--tight">
          <Icon name="alert" size={17} />
          <strong className="small">Important</strong>
        </div>
        <p className="small muted">
          LabelLens does not certify legal compliance, confirm an FSSAI license, or replace the
          current regulations, official guidance, or professional review. OCR and text matching can
          miss or misread label information.
        </p>
        <a href="https://www.fssai.gov.in/" target="_blank" rel="noreferrer" className="small">
          Visit the official FSSAI website →
        </a>
      </aside>
    </div>
  );
}
