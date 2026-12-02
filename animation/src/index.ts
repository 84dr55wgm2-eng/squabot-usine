import React from "react";
import { Composition, registerRoot } from "remotion";
import { BridgeShort, BRIDGE_FRAMES } from "./rail/Bridge";
const Root: React.FC = () => React.createElement(Composition, { id: "Rail", component: BridgeShort, durationInFrames: BRIDGE_FRAMES, fps: 30, width: 1080, height: 1920 });
registerRoot(Root);
