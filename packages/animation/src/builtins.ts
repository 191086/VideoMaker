import { registerElement } from "./registry";
import { BoundingBox, Shape } from "./components/Shapes";
import { TextBox, Formula } from "./components/Text";
import { Arrow } from "./components/Arrow";
import { CoordinateSystem, FunctionCurve } from "./components/Charts";
import { Flowchart } from "./components/Flowchart";
import { BarChart, FeatureMap, LineChart, Matrix } from "./components/DataViz";
import { Code } from "./components/Code";
import { ImageElement } from "./components/Image";
import { IouDemo } from "./components/IouDemo";
import { VideoElement } from "./components/Video";

// 内置组件注册。新增组件时在此登记，并与 scene-dsl 的 ELEMENT_PROP_SCHEMAS 保持同步。
registerElement("text", TextBox);
registerElement("formula", Formula);
registerElement("bounding_box", BoundingBox);
registerElement("shape", Shape);
registerElement("arrow", Arrow);
registerElement("coordinate_system", CoordinateSystem);
registerElement("function_curve", FunctionCurve);
registerElement("flowchart", Flowchart);
registerElement("bar_chart", BarChart);
registerElement("line_chart", LineChart);
registerElement("matrix", Matrix);
registerElement("feature_map", FeatureMap);
registerElement("code", Code);
registerElement("image", ImageElement);
registerElement("iou_demo", IouDemo);
registerElement("video", VideoElement);
