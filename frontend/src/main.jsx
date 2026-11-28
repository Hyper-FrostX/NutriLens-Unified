import { createRoot } from "react-dom/client";
import { createElement } from "react";
import { startFoodApp } from "../../food/frontend/src/main.js";
import "../../food/frontend/src/styles/tokens.css";
import "../../food/frontend/src/styles/base.css";
import "../../food/frontend/src/styles/layout.css";
import "../../food/frontend/src/styles/components.css";
import "../../food/frontend/src/styles/anim.css";
import "../../food/frontend/src/styles/pages.css";
import "./styles/unified.css";

async function mountLabel(outlet, slots) {
  const { default: LabelApp } = await import("./App.jsx");
  createRoot(outlet).render(createElement(LabelApp, { slots }));
}

startFoodApp({ mountLabel });
