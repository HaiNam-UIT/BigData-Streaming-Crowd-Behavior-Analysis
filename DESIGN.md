---
name: Plaza monitor
description: Two synchronized camera views above a shared ground plane.
colors:
  background: "#101817"
  text: "#f1f6f3"
  topbar: "#14201d"
  surface: "#172220"
  sunken: "#101a18"
  video: "#0d1513"
  border: "#30413b"
  secondary: "#a8b9b1"
  muted: "#889f94"
  positive: "#b3e789"
  cam01: "#83c8f3"
  cam03: "#fac087"
  both: "#b9ec9c"
  control: "#26362d"
  control-hover: "#33483a"
  control-text: "#ecf6ec"
  icon-hover: "#2a3b33"
typography:
  page-heading:
    fontFamily: '"Public Sans Variable", "Public Sans", system-ui, sans-serif'
    fontSize: "2.125rem"
    fontWeight: 630
    lineHeight: 1.12
    letterSpacing: "-0.035em"
  page-heading-narrow:
    fontSize: "1.625rem"
    fontWeight: 630
    lineHeight: 1.12
    letterSpacing: "-0.035em"
  map-heading:
    fontSize: "1rem"
    fontWeight: 650
    letterSpacing: "-0.015em"
  camera-heading:
    fontSize: "0.875rem"
    fontWeight: 650
  value:
    fontSize: "0.9375rem"
    fontWeight: 650
  control:
    fontSize: "0.8125rem"
    fontWeight: 630
  label:
    fontSize: "0.8125rem"
  metadata:
    fontSize: "0.75rem"
rounded:
  icon-button: "7px"
  control: "8px"
  panel: "14px"
  source-marker: "1px"
spacing:
  feed-gap: "16px"
  feed-gap-narrow: "12px"
  ground-gap: "22px"
  camera-inset: "15px"
components:
  freeze:
    backgroundColor: "{colors.control}"
    textColor: "{colors.control-text}"
    typography: "{typography.control}"
    rounded: "{rounded.control}"
    padding: "7px 13px"
  freeze-hover:
    backgroundColor: "{colors.control-hover}"
  fullscreen:
    textColor: "{colors.secondary}"
    rounded: "{rounded.icon-button}"
    width: "34px"
    height: "34px"
  fullscreen-hover:
    backgroundColor: "{colors.icon-hover}"
    textColor: "{colors.text}"
  live-status:
    textColor: "{colors.positive}"
    typography: "{typography.label}"
  flink-link:
    textColor: "{colors.secondary}"
    typography: "{typography.label}"
  camera-panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.panel}"
  camera-picture:
    backgroundColor: "{colors.video}"
  ground:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.panel}"
  ground-plot:
    backgroundColor: "{colors.sunken}"
    padding: "13px 15px 3px"
  source-marker:
    size: "8px"
  readings:
    typography: "{typography.label}"
    padding: "4px 0 4px 17px"
---

# Design System: Plaza monitor

## Overview

**Creative North Star** · Monitoring desk

The monitor pairs a bright video aperture with subdued pine-charcoal surroundings. Two synchronized feeds lead the page, with the unified ground plane immediately below.

The controls and readouts stay compact so the camera footage holds the viewer’s attention. Source colors and marker shapes let the viewer identify a camera or a cross-camera match at a glance.

**Key characteristics**

- Paired video feeds and one shared meter grid
- Pale text on flat, green-tinted surfaces
- Camera sources identified by color, shape, and label

## Colors

Pine-charcoal backgrounds and low-contrast rules frame the footage and ground plot. Near-white text carries titles and numeric readings, with gray-green for labels and muted icons.

- **Camera sources** use a cool blue circle for CAM01, a warm amber diamond for CAM03, and a pale green square for a match across both cameras.
- **Operational status** uses pale green for live replay, the match count, and keyboard focus. Amber marks a frozen view, reconnection, and fullscreen errors. Waiting and idle states use the secondary text color.
- **Controls** use a green-tinted fill for Freeze and Resume and a transparent surface for fullscreen. Both lighten on hover.

## Typography

Public Sans Variable is the shared family, followed by Public Sans, system UI, and sans-serif. The page heading uses tight tracking, with a smaller size on narrow screens. The map title and camera labels are semibold.

Control and status labels sit above the smaller metadata scale. Frame IDs, timestamps, capture skew, connection status, and map readings use tabular numerals. The grid uses 10.5px tick labels and 11px axis titles.

## Layout

The top bar and content share a centered column capped at 1380px, with 40px gutters at wider viewport sizes. Two equal feed columns keep their 16:9 apertures. The ground section places the grid beside the readings, with a 23% readings column and a 215px minimum.

At 960px and below, gutters shrink to 24px and the readings column becomes 210px. At 680px and below, gutters shrink to 14px, the feed heading can wrap, and the feeds stack in source order with a 12px gap. The grid then sits above the readings and the source legend wraps. The plot preserves equal meter scale on both axes and uses wider horizontal tick intervals when its width falls below 470px.

## Elevation & Depth

Flat tonal layers define the canvas, top bar, instrument panels, and recessed footage and plot fields. One-pixel borders separate regions. Buttons transition background and text color over 180ms with ease-out. The reduced-motion preference reduces transition duration to 0.01ms.

## Shapes

Camera and ground panels have 14px corners. The Freeze and Resume control has 8px corners, and the fullscreen button and loading plot use 7px corners. The camera panel clips the edges of the video and becomes square in fullscreen. A circle, rotated square, and 1px-rounded square identify the three map sources.

## Components

### Top bar

A camera icon anchors the wordmark. Connection status pairs a 7px dot with text so that idle, live, and paused states remain readable by name. The Flink link sits beside the status and gains an underline on hover.

### Freeze and fullscreen controls

Freeze and Resume share the same filled control and swap their label and icon together. The control is disabled until a frame pair arrives. Each camera has a 34px fullscreen control when supported, disabled until its frame arrives. A 2px pale green outline with a 4px offset marks keyboard focus.

### Camera panel

A source marker and camera name sit opposite the frame ID and fullscreen action. The video aperture contains the image at its original proportions and displays a short status while its frame is absent. The footer aligns the detection count, inference time, and capture timestamp beneath the image.

### Unified ground plane

The section header pairs the map title with a labeled source legend. The recessed plot carries a meter grid, and map markers reveal the track ID, source, and coordinates on hover. A ruled list presents estimated people, cross-camera matches, and single-view detections, with the match count highlighted in green. A status appears below the plot while positions are waiting or unavailable.
