// @zm/ui: the one Z-Matrix look on Mantine (D19 / ADR-001; a preset is a complete look, D19a).
// Apps and blocks import Mantine directly for everything else; this package holds the theme, the
// provider and the extras Mantine lacks.
export { AppFrame, type NavItem } from "./AppFrame";
export { AccentSwatches, AppearanceMenu, accentLabel } from "./AppearanceMenu";
export { AuthCard, SignInForm, notifyError, notifyInfo } from "./SignIn";
export { DataTable, type Column, type Paging, type Selection } from "./DataTable";
export { InviteLink } from "./InviteLink";
export { BrandImage, BrandMark, FILLER_SEEDS, Monogram, initials, type BrandLook } from "./Monogram";
export { MotionScope, motionOff, prefersReducedMotion, useMotionLevel, useViewTransition } from "./motion";
export { Notice } from "./Notice";
export { Num, formatNum } from "./Num";
export { PageHeader } from "./PageHeader";
export { PresetPicker } from "./PresetPicker";
export { PRESET_DESCRIPTIONS } from "./presetCopy";
export { RepairDialog, type RepairPreview } from "./RepairDialog";
export { StageStrip, StageTracker, type Stage, type StageState } from "./StageTracker";
export { STAGE_ICONS, stageIcon } from "./stageIcons";
export { StatusPill, type StatusTone } from "./StatusPill";
export {
  ACCENTS,
  BACKGROUNDS,
  DEFAULT_MOTION,
  DEFAULT_PRESET,
  MOTION,
  MOTION_LEVELS,
  PRESETS,
  SURFACES,
  TONE_COLORS,
  TYPE_SCALE,
  createZmTheme,
  isAccent,
  lookSurfaces,
  motionCssVariables,
  presetCssVariables,
  presetMotion,
  presetScheme,
  resolveAccent,
  resolvePreset,
  type Accent,
  type Background,
  type Density,
  type MotionLevel,
  type Preset,
  type PresetOverrides,
  type SchemeDefault,
  type Surface,
} from "./theme";
export { DISPLAY_FONTS, MONO_FONT_STACK, TEXT_FONT_STACK, displayFontStack, loadDisplayFont, type DisplayFontKey } from "./fonts";
export {
  APPEARANCE_USER_KEY,
  DEFAULT_SCHEME_KEY,
  ZmProvider,
  accentStorageKey,
  appearanceScope,
  schemeStorageKey,
  useAppearance,
  type AppearanceChange,
  type ZmClientLook,
  type ZmLookOverride,
} from "./ZmProvider";
export { History as HistoryIcon, Pencil as EditIcon } from "lucide-react";
