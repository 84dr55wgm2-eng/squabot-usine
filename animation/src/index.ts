import React from "react";
import { Composition, registerRoot } from "remotion";
import { BridgeShort, BRIDGE_FRAMES } from "./rail/Bridge";
import { SceneSquabot, SceneProps } from "./maison/Scene";
const vide: SceneProps = { plans: [], mots: [], duree: 2 };
const Root: React.FC = () => React.createElement(React.Fragment, null,
  React.createElement(Composition, { id: "Rail", component: BridgeShort, durationInFrames: BRIDGE_FRAMES, fps: 30, width: 1080, height: 1920 }),
  React.createElement(Composition, { id: "Squabot", component: SceneSquabot as any, durationInFrames: 60, fps: 30, width: 1080, height: 1920,
    defaultProps: vide, calculateMetadata: ({ props }: { props: SceneProps }) => ({ durationInFrames: Math.max(1, Math.round((props.duree || 2) * 30)) }) }));
registerRoot(Root);
