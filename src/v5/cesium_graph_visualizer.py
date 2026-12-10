"""
Cesium HTML visualization for networkX graphs representing satellite and ground station networks.
"""

import html
import json
import math
import os
import pathlib
import re
from typing import Any
from typing import Optional, Dict, Tuple

import networkx as nx
from sat_com_adapter.cesium_renderer.models import (
    CesiumProperty,
    CesiumRendererGroundObjectProperty,
    CesiumRendererShellProperty,
)
from sat_com_adapter.cesium_renderer.utils import color_to_rgba

# The .env file of the tutorials, at the root of the repository (ignored by git).
ENV_FILE = pathlib.Path(__file__).resolve().parents[2] / ".env"


def cesium_token(name: str = "CESIUM_TOKEN", env_file: pathlib.Path = ENV_FILE) -> Optional[str]:
    """
    Your Cesium Ion token (https://ion.cesium.com/tokens), kept out of the notebooks.

    Looks for `name` in the environment, then in `env_file` (the `.env` at the root of the
    repository), as a `CESIUM_TOKEN=<your token>` line. Returns None when there is none: the
    pages then use a free background imagery.
    """
    token = os.environ.get(name, "").strip()
    if token:
        return token
    if not env_file.is_file():
        return None
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, separator, value = line.partition("=")
        if separator and key.strip() == name:
            value = value.split(" #", 1)[0].strip().strip("'\"")
            return value or None
    return None


def css_color(color: str) -> str:
    """
    A satComTopology Cesium color name (`"DODGERBLUE"`, see `sat_com_adapter/CESIUM_COLOR.md`)
    as a CSS hex color. A CSS hex color (`"#2a78d6"`) is returned as is.
    """
    if color.startswith("#"):
        return color
    red, green, blue, _ = color_to_rgba(color)
    if (red, green, blue) == (0, 0, 0) and color.upper() != "BLACK":
        raise ValueError(f"Unknown Cesium color {color!r}: see sat_com_adapter/CESIUM_COLOR.md")
    return f"#{int(red):02x}{int(green):02x}{int(blue):02x}"


THEMES = ("screen", "paper")


def default_cesium_property(theme: str = "screen") -> CesiumProperty:
    """
    The style of the tutorials: ascending satellites in blue, descending ones in orange.
    Same configuration as satComTopology's `CesiumRenderer`: it can be given to both.

    `theme="paper"`: for a printed document. Dark colors far apart in lightness, so that
    they stay apart in black and white (navy ascending, orange descending, black ground
    stations and links, gray ISLs), and bigger satellites.
    """
    if theme == "paper":
        return CesiumProperty(
            cesium_renderer_shell_property=CesiumRendererShellProperty(
                ascending_satellite_color="NAVY",
                descending_satellite_color="DARKORANGE",
                satellites_size=48000,
                orbital_inter_satellite_link_color="DIMGRAY",
                adjacent_inter_satellite_link_color="DARKGRAY",
                inter_shell_satellite_link_color="DARKMAGENTA",
                inter_satellite_link_width=1.5,
                route_link_color="CRIMSON",
            ),
            cesium_renderer_ground_object_property=CesiumRendererGroundObjectProperty(
                ground_object_color="BLACK",
                ground_object_size=6000,
                ground_object_link_color="BLACK",
                ground_object_link_width=2,
            ),
        )
    return CesiumProperty(
        cesium_renderer_shell_property=CesiumRendererShellProperty(
            ascending_satellite_color="DODGERBLUE",
            descending_satellite_color="DARKORANGE",
            orbital_inter_satellite_link_color="DARKTURQUOISE",
            adjacent_inter_satellite_link_color="SLATEBLUE",
            inter_shell_satellite_link_color="DEEPPINK",
            inter_satellite_link_width=1.5,
        ),
        cesium_renderer_ground_object_property=CesiumRendererGroundObjectProperty(
            ground_object_color="ORCHID",
            ground_object_link_color="GOLD",
            ground_object_link_width=2.5,
        ),
    )


def _snake_to_title(key: str) -> str:
    return re.sub(r"_+", " ", key).title()


class HtmlFormatter:
    """
    Html formatter that supports both Pydantic models and raw dicts.
    """

    def __init__(self, data: dict):
        if  isinstance(data, dict):
            self.data = data
        else:
            raise TypeError(
                f"Expected BaseModel or dict, got {type(data)}"
            )

    def format(self) -> str:
        return self._format_dict(self.data)

    def _format_dict(self, data: dict, level: int = 0) -> str:
        html_output = "<table border='1' style='border-collapse: collapse;'>"
        for key, value in data.items():
            readable_key = _snake_to_title(str(key))
            html_output += "<tr>"
            html_output += (
                f"<td style='padding: 4px;'>"
                f"<b>{html.escape(str(readable_key))}</b></td>"
            )
            html_output += "<td style='padding: 4px;'>"
            html_output += self._format_value(value, level + 1)
            html_output += "</td></tr>"
        html_output += "</table>"
        return html_output

    def _format_value(self, value: Any, level: int) -> str:
        if isinstance(value, dict):
            return self._format_dict(value, level)

        elif isinstance(value, list):
            return (
                "<ul>"
                + "".join(
                    f"<li>{self._format_value(v, level)}</li>" for v in value
                )
                + "</ul>"
            )

        else:
            return html.escape(str(value))

class CesiumGraphVisualizer:
    """
    Generates Cesium HTML files for visualizing networkX graphs with geographic positions.
    """
    
    # Color scheme for different node types
    NODE_COLORS = {
        "GroundStation": "RED",
        "Satellite": "BLUE",
        "Walker": "GREEN",
    }
    
    # Color scheme for different edge types
    EDGE_COLORS = {
        "InterSatelliteLink": "CYAN",
        "GroundStationLink": "YELLOW",
        "GroundToGround": "ORANGE",
    }
    
    # Free background imagery, no token needed. Cesium shows each credit at the bottom of the globe:
    # keep it visible on screenshots, and cite it in a publication.
    IMAGERY = {
        # Satellite photos (Esri World Imagery): sharp down to street level.
        "esri_world_imagery": {
            "url": "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            "maximum_level": 19,
            "credit": "Esri, Maxar, Earthstar Geographics, and the GIS User Community",
        },
        # NASA Blue Marble with shaded relief and bathymetry (public domain): clean at globe scale.
        "nasa_blue_marble": {
            "url": "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/"
            "GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg",
            "maximum_level": 8,
            "credit": "NASA Blue Marble, NASA EOSDIS GIBS",
        },
    }

    # Cesium Ion imagery assets, by name (need a Cesium Ion token, and the asset in your Ion account).
    ION_IMAGERY_ASSETS = {
        # Natural Earth II at full resolution (the CesiumJS one is a 2048 x 1024 preview).
        "natural_earth_ion": 3813,
    }

    def __init__(
        self,
        graph: nx.Graph,
        title: str = "Network Graph Visualization",
        cesium_token: Optional[str] = None,
        imagery: Optional[str | int] = None,
        high_quality: bool = False,
        theme: str = "screen",
    ):
        """
        Initialize the visualizer with a networkX graph.

        Args:
            graph: A networkX graph with node attributes including 'position' (dict with 'latitude', 'longitude', 'altitude')
            title: Title for the HTML document
            cesium_token: Cesium Ion token (https://ion.cesium.com/tokens): the globe then uses the Cesium Ion
                imagery (Bing Maps aerial), with the layer picker.
            imagery: background without a token: "natural_earth" (offline, shipped with CesiumJS, low
                resolution), "esri_world_imagery" or "nasa_blue_marble" (online, see `IMAGERY`). Defaults to
                the Cesium Ion imagery with a token, "natural_earth" without. With a token, also a Cesium Ion
                imagery asset: its id (an int, e.g. 3813), or a name of `ION_IMAGERY_ASSETS` ("natural_earth_ion").
            high_quality: for screenshots. Renders at the full pixel density of the screen, with anti-aliasing,
                and loads sharper tiles. Every page has a "Save PNG" button, exporting the globe at twice the
                resolution of the screen.
            theme: "screen" (dark sky) or "paper", for a printed document: white background around the globe,
                no sky, no lighting (no night side); the imagery is kept (use "natural_earth_ion" for the
                full-resolution Natural Earth II). The animated page also draws shapes readable in black and white.
        """
        if theme not in THEMES:
            raise ValueError(f"Unknown theme {theme!r}: {', '.join(THEMES)}")
        ion_asset_id = self.ION_IMAGERY_ASSETS.get(imagery, imagery) if not isinstance(imagery, bool) else None
        if isinstance(ion_asset_id, int):
            if not cesium_token:
                raise ValueError(f"Imagery {imagery!r} is a Cesium Ion asset: it needs a cesium_token")
        elif imagery is not None and imagery != "natural_earth" and imagery not in self.IMAGERY:
            raise ValueError(
                f"Unknown imagery {imagery!r}: natural_earth, {', '.join(self.IMAGERY)}, "
                f"{', '.join(self.ION_IMAGERY_ASSETS)} or a Cesium Ion asset id"
            )
        self.graph = graph
        self.title = title
        self.cesium_token = cesium_token
        self.imagery = imagery
        self.high_quality = high_quality
        self.theme = theme

    def _base_layer_js(self) -> str:
        ion_asset_id = self.ION_IMAGERY_ASSETS.get(self.imagery, self.imagery)
        if isinstance(ion_asset_id, int) and not isinstance(ion_asset_id, bool):
            return f"Cesium.ImageryLayer.fromProviderAsync(Cesium.IonImageryProvider.fromAssetId({ion_asset_id}))"
        if self.imagery in self.IMAGERY:
            imagery = self.IMAGERY[self.imagery]
            return f"""new Cesium.ImageryLayer(new Cesium.UrlTemplateImageryProvider({{
                url: {json.dumps(imagery["url"])},
                maximumLevel: {imagery["maximum_level"]},
                credit: {json.dumps(imagery["credit"])}
            }}))"""
        return """Cesium.ImageryLayer.fromProviderAsync(
                Cesium.TileMapServiceImageryProvider.fromUrl(
                    Cesium.buildModuleUrl("Assets/Textures/NaturalEarthII")
                )
            )"""

    def _quality_js(self) -> str:
        """Screenshot quality settings."""
        if not self.high_quality:
            return ""
        return """
        // Screenshot quality: full pixel density, anti-aliasing, sharper tiles.
        viewer.useBrowserRecommendedResolution = false;
        viewer.scene.msaaSamples = 4;
        viewer.scene.postProcessStages.fxaa.enabled = true;
        viewer.scene.globe.maximumScreenSpaceError = 1;"""

    def _theme_js(self) -> str:
        """Paper theme: white background around the globe, no sky, sun, moon or atmosphere. The imagery is kept."""
        if self.theme != "paper":
            return ""
        return """
        // Paper theme: white background around the globe, no sky. The Earth keeps its imagery.
        viewer.scene.backgroundColor = Cesium.Color.WHITE;
        if (viewer.scene.skyBox) { viewer.scene.skyBox.show = false; }
        if (viewer.scene.sun) { viewer.scene.sun.show = false; }
        if (viewer.scene.moon) { viewer.scene.moon.show = false; }
        if (viewer.scene.skyAtmosphere) { viewer.scene.skyAtmosphere.show = false; }
        viewer.scene.fog.enabled = false;
        viewer.scene.globe.showGroundAtmosphere = false;
        viewer.scene.globe.enableLighting = false;
        viewer.scene.globe.baseColor = Cesium.Color.WHITE;"""

    def _screenshot_js(self) -> str:
        """The "Save PNG" button."""
        file_name = re.sub(r"[^A-Za-z0-9]+", "_", self.title).strip("_").lower() or "cesium"
        return f"""

        // "Save PNG": render the globe once at twice the resolution, and download it.
        (function () {{
            var button = document.createElement("button");
            button.className = "cesium-button";
            button.textContent = "Save PNG";
            button.title = "Download the globe at twice the screen resolution";
            button.style.cssText = "position:absolute;top:5px;left:5px;z-index:10;";
            viewer.container.appendChild(button);
            button.addEventListener("click", function () {{
                var previousScale = viewer.resolutionScale;
                viewer.resolutionScale = previousScale * 2;
                var removeListener = viewer.scene.postRender.addEventListener(function () {{
                    removeListener();
                    var link = document.createElement("a");
                    var time = Cesium.JulianDate.toIso8601(viewer.clock.currentTime, 0).replace(/[:]/g, "-");
                    link.download = {json.dumps(file_name)} + "_" + time + ".png";
                    link.href = viewer.scene.canvas.toDataURL("image/png");
                    link.click();
                    viewer.resolutionScale = previousScale;
                }});
                viewer.scene.requestRender();
            }});
        }})();"""

    def _viewer_js(self, animated: bool = False) -> str:
        """JavaScript creating the Cesium `viewer`, with or without the clock widgets."""
        widgets = "true" if animated else "false"
        # Keep the drawing buffer, so the "Save PNG" button can read the canvas.
        context = "contextOptions: { webgl: { preserveDrawingBuffer: true } },"
        setup = self._quality_js() + self._theme_js() + self._screenshot_js()
        if self.cesium_token and self.imagery is None:
            return f"""
        Cesium.Ion.defaultAccessToken = {json.dumps(self.cesium_token)};
        var viewer = new Cesium.Viewer('cesiumContainer', {{
            timeline: {widgets},
            animation: {widgets},
            navigationInstructionsInitiallyVisible: false,
            {context}
        }});{setup}"""
        token = f"\n        Cesium.Ion.defaultAccessToken = {json.dumps(self.cesium_token)};" if self.cesium_token else ""
        return f"""{token}
        // Background imagery: {self.imagery or "natural_earth"}.
        var viewer = new Cesium.Viewer('cesiumContainer', {{
            timeline: {widgets},
            animation: {widgets},
            navigationInstructionsInitiallyVisible: false,
            baseLayerPicker: false,
            geocoder: false,
            {context}
            baseLayer: {self._base_layer_js()},
        }});{setup}"""

    def _get_node_color(self, node_data: Dict) -> str:
        """Get color for a node: its orbital phase for a satellite (NetworkX export), else its type."""
        orbital_phase = str(node_data.get("orbital_phase", "")).lower()
        if orbital_phase in ("ascending", "descending"):
            shell_property = default_cesium_property().cesium_renderer_shell_property
            return (
                shell_property.ascending_satellite_color
                if orbital_phase == "ascending"
                else shell_property.descending_satellite_color
            )
        node_type = node_data.get("type", "Unknown")
        return self.NODE_COLORS.get(node_type, "WHITE")
    
    def _get_edge_color(self, edge_data: Dict) -> str:
        """Get color for an edge based on its type."""
        edge_type = edge_data.get("type", "Unknown")
        return self.EDGE_COLORS.get(edge_type, "WHITE")
    
    def _extract_position(self, position_data: Dict) -> Tuple[float, float, float]:
        """
        Extract (longitude, latitude, altitude) from position data.
        
        Args:
            position_data: Dictionary with keys 'longitude', 'latitude', 'altitude'
            
        Returns:
            Tuple of (longitude, latitude, altitude)
        """
        lon = position_data.get("longitude", 0.0)
        lat = position_data.get("latitude", 0.0)
        alt = position_data.get("altitude", 0.0)
        return (lon, lat, alt)
    
    def _get_node_position(self, node_data: Dict) -> Tuple[float, float, float]:
        """
        Get node position, checking 'position' first, then 'spatial_position_info' as fallback.
        
        Args:
            node_data: The node data dictionary
            
        Returns:
            Tuple of (longitude, latitude, altitude)
        """
        # Try 'position' first
        position = node_data.get("position")
        if position and isinstance(position, dict):
            return self._extract_position(position)
        
        # Fallback to 'spatial_position_info'
        spatial_info = node_data.get("spatial_position_info")
        if spatial_info and isinstance(spatial_info, dict):
            return self._extract_position(spatial_info)
        
        # Default to (0, 0, 0)
        return (0.0, 0.0, 0.0)
    
    def _create_node_entity(self, node_id: int, node_data: Dict, node_index: int) -> str:
        """
        Create a Cesium entity for a node (satellite or ground station).
        
        Args:
            node_id: The node identifier
            node_data: The node data dictionary
            node_index: Index for unique ID generation
            
        Returns:
            JavaScript code for adding the entity
        """
        lon, lat, alt = self._get_node_position(node_data)
        
        node_type = node_data.get("type", "Unknown")
        color = self._get_node_color(node_data)
        radius = 50000 if node_type == "GroundStation" else 30000
        
        # Create properties for the entity
        properties = {
            "type": node_type,
            "id": node_id,
            "latitude": lat,
            "longitude": lon,
            "altitude": alt,
        }
        
        # Add any additional attributes
        for key, value in node_data.items():
            if key not in ["position", "type"] and isinstance(value, (str, int, float, bool)):
                properties[key] = value
        
        properties_json = json.dumps(properties)
        
        return f"""
    viewer.entities.add({{
        name: "{node_type}: {node_id}",
        id: "node_{node_index}",
        description: "{HtmlFormatter(node_data).format()}",
        properties: {properties_json},
        position: Cesium.Cartesian3.fromDegrees({lon}, {lat}, {alt}),
        ellipsoid: {{
            radii: new Cesium.Cartesian3({radius}, {radius}, {radius}),
            material: Cesium.Color.{color}.withAlpha(0.75),
            outline: true,
            outlineColor: Cesium.Color.{color}
        }},
        label: {{
            text: "{node_id}",
            font: "14px sans-serif",
            pixelOffset: new Cesium.Cartesian2(0, -20),
            fillColor: Cesium.Color.WHITE,
            outlineColor: Cesium.Color.BLACK,
            outlineWidth: 2,
            style: Cesium.LabelStyle.FILL_AND_OUTLINE
        }}
    }});
"""
    
    def _create_edge_entity(self, u: int, v: int, edge_data: Dict, edge_index: int) -> str:
        """
        Create a Cesium entity for an edge (link between nodes).
        
        Args:
            u: Source node
            v: Target node
            edge_data: The edge data dictionary
            edge_index: Index for unique ID generation
            
        Returns:
            JavaScript code for adding the entity
        """
        u_data = self.graph.nodes[u]
        v_data = self.graph.nodes[v]
        
        u_lon, u_lat, u_alt = self._get_node_position(u_data)
        v_lon, v_lat, v_alt = self._get_node_position(v_data)
        
        edge_type = edge_data.get("type", "Unknown")
        color = self._get_edge_color(edge_data)
        
        distance = edge_data.get("distance", 0)
        latency = edge_data.get("latency", 0)
        
        # Create properties for the edge
        properties = {
            "type": edge_type,
            "source": u,
            "target": v,
            "distance": distance,
            "latency": latency,
        }
        
        properties_json = json.dumps(properties)
        
        arc_type = "GEODESIC" if edge_type in ["GroundStationLink", "GroundObjectLink"] else "NONE"
        
        return f"""
    viewer.entities.add({{
        name: "Link {u} -> {v}",
        description: "{edge_type}: {u} to {v} (distance: {distance:.2f} km, latency: {latency:.6f} ms) {HtmlFormatter(edge_data).format()}",
        properties: {properties_json},
        polyline: {{
            positions: Cesium.Cartesian3.fromDegreesArrayHeights([
                {u_lon}, {u_lat}, {u_alt},
                {v_lon}, {v_lat}, {v_alt}
            ]),
            width: 2,
            arcType: Cesium.ArcType.{arc_type},
            material: Cesium.Color.{color}.withAlpha(0.6)
        }}
    }});
"""
    
    def generate_html(self, output_path: Optional[str] = None) -> str:
        """
        Generate the complete HTML file with Cesium visualization.
        
        Args:
            output_path: Path to save the HTML file. If None, returns HTML string.
            
        Returns:
            HTML string if output_path is None, otherwise None
        """
        # Generate node entities
        node_entities = []
        for node_index, (node_id, node_data) in enumerate(self.graph.nodes(data=True)):
            node_entities.append(self._create_node_entity(node_id, node_data, node_index))
        
        # Generate edge entities
        edge_entities = []
        for edge_index, (u, v, edge_data) in enumerate(self.graph.edges(data=True)):
            edge_entities.append(self._create_edge_entity(u, v, edge_data, edge_index))
        
        # Combine all entities
        all_entities = "\n".join(node_entities + edge_entities)
        
        # Get graph statistics
        num_nodes = self.graph.number_of_nodes()
        num_edges = self.graph.number_of_edges()
        
        ground_stations = sum(1 for _, d in self.graph.nodes(data=True) if d.get("type") == "GroundStation")
        satellites = sum(1 for _, d in self.graph.nodes(data=True) if d.get("type") == "Satellite")
        walkers = sum(1 for _, d in self.graph.nodes(data=True) if d.get("type") == "Walker")
        
        # Create the HTML template
        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{self.title}</title>
<script src="https://cesium.com/downloads/cesiumjs/releases/1.110/Build/Cesium/Cesium.js"></script>
<link href="https://cesium.com/downloads/cesiumjs/releases/1.110/Build/Cesium/Widgets/widgets.css" rel="stylesheet">
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        html, body {{
            width: 100%;
            height: 100%;
            font-family: Arial, sans-serif;
        }}
        #cesiumContainer {{
            width: 100%;
            height: calc(100% - 200px);
            position: relative;
            overflow: hidden;
        }}
        #info-panel {{
            width: 100%;
            height: 200px;
            background-color: #f0f0f0;
            border-top: 2px solid #333;
            overflow-y: auto;
            padding: 20px;
            box-shadow: 0 -2px 10px rgba(0, 0, 0, 0.1);
        }}
        .info-row {{
            display: flex;
            justify-content: space-around;
            margin-bottom: 10px;
            flex-wrap: wrap;
        }}
        .info-item {{
            min-width: 200px;
            padding: 10px;
            background-color: white;
            border-radius: 5px;
            margin: 5px;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
        }}
        .info-label {{
            font-weight: bold;
            color: #333;
        }}
        .info-value {{
            color: #666;
            margin-top: 5px;
        }}
        .color-legend {{
            display: flex;
            gap: 20px;
            flex-wrap: wrap;
            margin-bottom: 15px;
        }}
        .legend-item {{
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .legend-color {{
            width: 20px;
            height: 20px;
            border-radius: 50%;
            border: 1px solid #333;
        }}
        @import url(https://cesium.com/downloads/cesiumjs/releases/1.104/Widgets/widgets.css);
    </style>
</head>
<body>
    <div id="cesiumContainer"></div>
    <div id="info-panel">
        <h3>{self.title}</h3>
        <div class="color-legend">
            <div class="legend-item">
                <div class="legend-color" style="background-color: #FF0000;"></div>
                <span>Ground Station</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #0000FF;"></div>
                <span>Satellite</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #00FF00;"></div>
                <span>Walker Satellite</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #00FFFF;"></div>
                <span>Inter-Satellite Link</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #FFFF00;"></div>
                <span>Ground Station Link</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background-color: #FFA500;"></div>
                <span>Ground-to-Ground Link</span>
            </div>
        </div>
        <div class="info-row">
            <div class="info-item">
                <div class="info-label">Total Nodes</div>
                <div class="info-value">{num_nodes}</div>
            </div>
            <div class="info-item">
                <div class="info-label">Total Edges</div>
                <div class="info-value">{num_edges}</div>
            </div>
            <div class="info-item">
                <div class="info-label">Ground Stations</div>
                <div class="info-value">{ground_stations}</div>
            </div>
            <div class="info-item">
                <div class="info-label">SSO Satellites</div>
                <div class="info-value">{satellites}</div>
            </div>
            <div class="info-item">
                <div class="info-label">Walker Satellites</div>
                <div class="info-value">{walkers}</div>
            </div>
        </div>
    </div>

    <script>
{self._viewer_js(animated=False)}

        // Set default view to show the whole Earth
        viewer.camera.setView({{
            destination: Cesium.Cartesian3.fromDegrees(0, 30, 50000000)
        }});

        // Add all entities
{all_entities}

        // Handle entity selection
        var handler = new Cesium.ScreenSpaceEventHandler(viewer.canvas);
        handler.setInputAction(function onLeftClick(movement) {{
            var pickedObject = viewer.scene.pick(movement.position);
            if (Cesium.defined(pickedObject)) {{
                var entity = pickedObject.id;
                if (entity && entity.properties) {{
                    console.log("Selected Entity:", entity.name);
                    console.log("Properties:", entity.properties);
                }}
            }}
        }}, Cesium.ScreenSpaceEventType.LEFT_CLICK);

        // Enable depth testing for better visualization
        viewer.scene.globe.depthTestAgainstTerrain = true;
    </script>
</body>
</html>
"""
        
        if output_path:
            # Create parent directories if needed
            output_file = pathlib.Path(output_path)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            
            with open(output_file, 'w') as f:
                f.write(html_content)
            
            print(f"Cesium HTML file generated: {output_file}")
            return None
        else:
            return html_content


class AnimatedCesiumGraphVisualizer(CesiumGraphVisualizer):
    """
    Generates a time-animated Cesium HTML page from a networkX graph recorded over a
    simulation. Same input as `CesiumGraphVisualizer`, with extra attributes:

    - node `positions`: list of samples `(time, longitude, latitude, altitude_m)`,
      `time` being a `datetime`. Cesium interpolates between samples. A node with
      `static=True` (e.g. a ground station) only needs one sample.
    - node `label_samples` (optional): list of `(time, text)`: the label of the node
      changes over time (e.g. a latency). Defaults to its `name`.
    - node `label_offset` (optional): `(x, y)` pixel offset of the label, to separate
      the labels of close nodes. Defaults to `(0, -18)`.
    - edge `intervals`: list of `(start, end)` datetimes during which the link exists.

    Colors and link widths come from a satComTopology `CesiumProperty`, the configuration
    of its `CesiumRenderer` (`cesium_property`, defaults to `default_cesium_property()`):
    - satellites (`type="Satellite"`): `ascending_satellite_color` while the satellite
      goes north, `descending_satellite_color` while it goes south (computed from its
      `positions`), `satellites_size` (30000 = 8 px). Per shell with
      `shell_custom_properties`, matched on the node `shell`.
    - ISLs, per edge `direction` (`orbital`, `adjacent`, `inter_shell`): the
      `*_inter_satellite_link_color` and `inter_satellite_link_width` of the shell of
      their ends. An inter-shell link takes the first shell of `shell_custom_properties`
      among its two ends, else the default shell property.
    - ground objects and `ground` links: `cesium_renderer_ground_object_property`, per
      node `ground_domain` with `ground_object_domain_custom_properties`.
    Colors are Cesium names (`sat_com_adapter/CESIUM_COLOR.md`) or CSS hex colors.

    `theme="paper"` (for a printed document): white background around the globe, imagery kept;
    satellites drawn as ▲ while ascending and ▼ while descending, ground stations as ■,
    so the phase does not rely on color; dashed ground links; the first highlighted path
    outlined in black, the next ones dashed (also in the chart); black labels. Without a
    `cesium_property`, the colors are `default_cesium_property("paper")`.

    `live_values`: `{label: [(time, text), ...]}`, values shown in the info panel,
    each one updated to its latest sample as the clock runs.

    `highlighted_paths`: `{label: {"color": css, "samples": [(time, [node ids])]}}`,
    (`color` defaults to the `route_link_color` of the default shell property), a path per sample time (e.g. a shortest path computed at each tick). Each hop is
    underlined in the path color until the next sample. Other links are dimmed.

    `time_series`: `{"title": str, "unit": str, "series": {label: {"color": css,
    "samples": [(time, value)]}}}`, drawn as a line chart below the globe, with a
    cursor following the clock. A `None` or infinite value leaves a gap. Click the
    chart to jump to that time.

    `trail_seconds`: length of the trail drawn behind each moving node. 0 draws none.

    `panel`: where the info panel (legend, counters, live values, chart) goes.
    - "overlay" (default): a compact, semi-transparent card floating over the top-left of the
      globe, which keeps the whole window. Click its title bar to fold it, drag its bottom-right
      corner to resize it (the chart follows).
    - "bottom": the former layout, a strip under the globe (its title bar folds it too).
    `panel_collapsed`: open the page with the panel folded.
    The "Save PNG" button exports the globe only, without the panel, in both layouts.

    The page plays the simulation with Cesium's clock: use the timeline to scrub.
    """

    PANELS = ("overlay", "bottom")

    # direction -> legend label, in legend order
    LINK_LABELS = {
        "orbital": "orbital ISL",
        "adjacent": "adjacent ISL",
        "inter_shell": "inter-shell ISL",
        "ground": "ground link",
    }
    # Pixel size of a point for the default sizes of CesiumProperty (meters in CesiumRenderer).
    SATELLITE_PIXELS_PER_DEFAULT_SIZE = 8 / 30000
    GROUND_OBJECT_PIXELS_PER_DEFAULT_SIZE = 12 / 5000

    def __init__(
        self,
        graph: nx.Graph,
        start_time,
        end_time,
        title: str = "Animated Network Graph",
        cesium_token: Optional[str] = None,
        trail_seconds: int = 900,
        playback_speed: int = 60,
        live_values: Optional[Dict[str, list]] = None,
        highlighted_paths: Optional[Dict[str, dict]] = None,
        time_series: Optional[dict] = None,
        cesium_property: Optional[CesiumProperty] = None,
        imagery: Optional[str | int] = None,
        high_quality: bool = False,
        theme: str = "screen",
        panel: str = "overlay",
        panel_collapsed: bool = False,
    ):
        super().__init__(graph, title, cesium_token, imagery=imagery, high_quality=high_quality, theme=theme)
        if panel not in self.PANELS:
            raise ValueError(f"Unknown panel {panel!r}: {', '.join(self.PANELS)}")
        self.panel = panel
        self.panel_collapsed = panel_collapsed
        self.start_time = start_time
        self.end_time = end_time
        self.trail_seconds = trail_seconds
        self.playback_speed = playback_speed
        self.live_values = live_values or {}
        self.highlighted_paths = highlighted_paths or {}
        self.time_series = time_series
        self.cesium_property = cesium_property or default_cesium_property(theme)

        # Same lookups as satComTopology's CesiumFormat.
        self.shells_custom_properties = {
            custom.shell_identifier: custom.cesium_property for custom in self.cesium_property.shell_custom_properties
        }
        self.ground_domains_custom_properties = {
            custom.ground_object_domain: custom.cesium_property
            for custom in self.cesium_property.ground_object_domain_custom_properties
        }

    @staticmethod
    def _node_group(node_data: Dict) -> str:
        return str(node_data.get("shell") or node_data.get("type", "Unknown"))

    @staticmethod
    def _is_satellite(node_data: Dict) -> bool:
        return node_data.get("type") == "Satellite"

    def _shell_property(self, node_data: Dict) -> CesiumRendererShellProperty:
        return self.shells_custom_properties.get(
            node_data.get("shell"), self.cesium_property.cesium_renderer_shell_property
        )

    def _ground_object_property(self, node_data: Dict) -> CesiumRendererGroundObjectProperty:
        return self.ground_domains_custom_properties.get(
            node_data.get("ground_domain"), self.cesium_property.cesium_renderer_ground_object_property
        )

    def _node_style(self, node_data: Dict) -> Dict:
        """Legend group, ascending / descending colors and pixel size of a node."""
        if self._is_satellite(node_data):
            shell_property = self._shell_property(node_data)
            return {
                "kind": "satellite",
                "ascending": css_color(shell_property.ascending_satellite_color),
                "descending": css_color(shell_property.descending_satellite_color),
                "size": round(shell_property.satellites_size * self.SATELLITE_PIXELS_PER_DEFAULT_SIZE, 1),
            }
        ground_property = self._ground_object_property(node_data)
        color = css_color(ground_property.ground_object_color)
        return {
            "kind": "ground",
            "ascending": color,
            "descending": color,
            "size": round(ground_property.ground_object_size * self.GROUND_OBJECT_PIXELS_PER_DEFAULT_SIZE, 1),
        }

    def _edge_style(self, a_data: Dict, b_data: Dict, direction: str) -> Tuple[str, float]:
        """(CSS color, width) of a link, from the shell or ground object property of its ends."""
        if direction == "ground":
            ground_data = b_data if self._is_satellite(a_data) else a_data
            ground_property = self._ground_object_property(ground_data)
            return css_color(ground_property.ground_object_link_color), ground_property.ground_object_link_width

        shells = (a_data.get("shell"), b_data.get("shell"))
        shell_property = next(
            (
                custom.cesium_property
                for custom in self.cesium_property.shell_custom_properties
                if custom.shell_identifier in shells
            ),
            self.cesium_property.cesium_renderer_shell_property,
        )
        color = {
            "orbital": shell_property.orbital_inter_satellite_link_color,
            "adjacent": shell_property.adjacent_inter_satellite_link_color,
            "inter_shell": shell_property.inter_shell_satellite_link_color,
        }.get(direction, "WHITE")
        return css_color(color), shell_property.inter_satellite_link_width

    def _phase_changes(self, samples: list) -> list:
        """[[seconds, ascending], ...] at each change of orbital phase: ascending while the latitude grows."""
        changes = []
        for index, (moment, _, latitude, _) in enumerate(samples):
            if index + 1 < len(samples):
                ascending = samples[index + 1][2] >= latitude
            elif index > 0:
                ascending = latitude >= samples[index - 1][2]
            else:
                ascending = True
            if not changes or changes[-1][1] != ascending:
                changes.append([self._seconds(moment), ascending])
        return changes

    def _seconds(self, moment) -> float:
        return round((moment - self.start_time).total_seconds(), 3)

    def _text_samples(self, samples) -> list:
        """[(time, text), ...] -> [[seconds, text], ...] sorted by time."""
        return [[self._seconds(moment), str(text)] for moment, text in sorted(samples, key=lambda s: s[0])]

    @staticmethod
    def _static_attributes(data: Dict) -> Dict:
        return {
            key: value
            for key, value in data.items()
            if key not in ("positions", "intervals", "label_samples") and isinstance(value, (str, int, float, bool))
        }

    def _nodes_payload(self) -> list:
        nodes = []
        for node_id, data in self.graph.nodes(data=True):
            positions = sorted(data.get("positions", []), key=lambda s: s[0])
            samples = []
            for moment, longitude, latitude, altitude in positions:
                samples += [self._seconds(moment), round(longitude, 5), round(latitude, 5), round(altitude, 1)]
            if not samples:
                continue
            style = self._node_style(data)
            static = bool(data.get("static", False))
            nodes.append(
                {
                    "id": str(node_id),
                    "name": str(data.get("name", node_id)),
                    "group": self._node_group(data),
                    "ascending": style["ascending"],
                    "descending": style["descending"],
                    "size": style["size"],
                    "kind": style["kind"],
                    "phases": [[0, True]] if static or style["kind"] == "ground" else self._phase_changes(positions),
                    "static": static,
                    "description": HtmlFormatter(self._static_attributes(data)).format(),
                    "samples": samples,
                    "labels": self._text_samples(data.get("label_samples", [])),
                    "offset": list(data.get("label_offset", (0, -18))),
                }
            )
        return nodes

    def _edges_payload(self) -> list:
        edges = []
        for u, v, data in self.graph.edges(data=True):
            intervals = [[self._seconds(start), self._seconds(end)] for start, end in data.get("intervals", [])]
            if not intervals:
                continue
            direction = str(data.get("direction", data.get("type", "Unknown")))
            color, width = self._edge_style(self.graph.nodes[u], self.graph.nodes[v], direction)
            edges.append(
                {
                    "a": str(u),
                    "b": str(v),
                    "direction": direction,
                    "color": color,
                    "width": width,
                    "description": HtmlFormatter(self._static_attributes(data)).format(),
                    "intervals": intervals,
                }
            )
        return edges

    PATH_WIDTHS = [12, 7, 4]
    PAPER_PATH_WIDTHS = [8, 5, 3]
    # Dash pattern of the second, third... series of the chart in the paper theme.
    PAPER_DASH = "7 5"

    @staticmethod
    def _hop_key(a, b) -> tuple:
        a, b = str(a), str(b)
        return (a, b) if a <= b else (b, a)

    def _path_widths(self) -> list:
        return self.PAPER_PATH_WIDTHS if self.theme == "paper" else self.PATH_WIDTHS

    def _dashed(self, index: int) -> bool:
        """Paper theme: every highlighted path and chart series after the first one is dashed."""
        return self.theme == "paper" and index > 0

    def _route_color(self, route: dict) -> str:
        return css_color(route.get("color") or self.cesium_property.cesium_renderer_shell_property.route_link_color)

    def _routes_payload(self) -> list:
        """Each path sample holds until the next one: merge it into per-hop intervals."""
        routes = []
        for index, (label, route) in enumerate(self.highlighted_paths.items()):
            samples = sorted(route["samples"], key=lambda sample: sample[0])
            hops = {}
            for position, (moment, path) in enumerate(samples):
                begin = self._seconds(moment)
                end = self._seconds(samples[position + 1][0] if position + 1 < len(samples) else self.end_time)
                if end <= begin:
                    continue
                for a, b in zip(path, path[1:]):
                    intervals = hops.setdefault(self._hop_key(a, b), [])
                    if intervals and intervals[-1][1] == begin:
                        intervals[-1][1] = end
                    else:
                        intervals.append([begin, end])
            routes.append(
                {
                    "label": label,
                    "color": self._route_color(route),
                    "width": self._path_widths()[min(index, len(self._path_widths()) - 1)],
                    "hops": [{"a": a, "b": b, "intervals": intervals} for (a, b), intervals in hops.items()],
                }
            )
        return routes

    def _chart_payload(self) -> Optional[dict]:
        if not self.time_series:
            return None

        def clean(value):
            if value is None or (isinstance(value, float) and math.isinf(value)):
                return None
            return round(float(value), 3)

        return {
            "title": self.time_series.get("title", ""),
            "unit": self.time_series.get("unit", ""),
            "series": [
                {
                    "label": label,
                    "color": css_color(series["color"]),
                    "dash": self.PAPER_DASH if self._dashed(index) else "",
                    "points": [
                        [self._seconds(moment), clean(value)]
                        for moment, value in sorted(series["samples"], key=lambda sample: sample[0])
                    ],
                }
                for index, (label, series) in enumerate(self.time_series["series"].items())
            ],
        }

    def _directions_in_use(self) -> list:
        """The link directions present in the graph, in legend order (legend and counters)."""
        directions = {
            str(data.get("direction", data.get("type", "Unknown"))) for _, _, data in self.graph.edges(data=True)
        }
        return [direction for direction in self.LINK_LABELS if direction in directions]

    def _legend_html(self) -> str:
        def dot(color, size=14):
            return (
                f'<div class="legend-color" style="background-color: {color}; width: {size}px; height: {size}px;"></div>'
            )

        def item(swatch, label):
            return f'<div class="legend-item">{swatch}<span>{html.escape(label)}</span></div>'

        paper = self.theme == "paper"

        def shape(kind, color, size):
            """Paper theme: the shape drawn on the globe (▲ ascending, ▼ descending, ■ ground)."""
            points = {"up": "8,1.5 14.5,14.5 1.5,14.5", "down": "1.5,1.5 14.5,1.5 8,14.5"}
            body = (
                f'<polygon points="{points[kind]}"' if kind in points else '<rect x="2" y="2" width="12" height="12"'
            )
            return (
                f'<svg width="{size}" height="{size}" viewBox="0 0 16 16" aria-hidden="true">'
                f'{body} fill="{color}" stroke="#000" stroke-width="1.5"/></svg>'
            )

        def line(color, width, dashed):
            height = max(2, min(6, width + 1))
            if dashed:
                return f'<div class="legend-line" style="background: none; height: 0; border-top: {height}px dashed {color};"></div>'
            return f'<div class="legend-line" style="background-color: {color}; height: {height}px;"></div>'

        # Nodes: one entry per style, listing the shells (or ground groups) that share it.
        node_styles = {}
        for _, data in self.graph.nodes(data=True):
            style = self._node_style(data)
            key = (style["kind"], style["ascending"], style["descending"], style["size"])
            groups = node_styles.setdefault(key, [])
            if self._node_group(data) not in groups:
                groups.append(self._node_group(data))
        satellite_styles = [key for key in node_styles if key[0] == "satellite"]
        items = []
        for key, groups in node_styles.items():
            kind, ascending, descending, size = key
            size = max(8, min(18, size + 4))
            if kind == "ground":
                items.append(item(shape("square", ascending, size) if paper else dot(ascending, size), ", ".join(groups)))
                continue
            prefix = f"{', '.join(groups)} " if len(satellite_styles) > 1 else ""
            items.append(item(shape("up", ascending, size) if paper else dot(ascending, size), f"{prefix}ascending"))
            items.append(item(shape("down", descending, size) if paper else dot(descending, size), f"{prefix}descending"))

        link_styles = []
        for u, v, data in self.graph.edges(data=True):
            direction = str(data.get("direction", data.get("type", "Unknown")))
            style = (direction, *self._edge_style(self.graph.nodes[u], self.graph.nodes[v], direction))
            if style not in link_styles:
                link_styles.append(style)
        order = list(self.LINK_LABELS)
        link_styles.sort(key=lambda style: order.index(style[0]) if style[0] in order else len(order))
        items += [
            item(line(color, width, paper and direction == "ground"), self.LINK_LABELS.get(direction, direction))
            for direction, color, width in link_styles
        ]
        for index, (label, route) in enumerate(self.highlighted_paths.items()):
            color = self._route_color(route)
            if self._dashed(index):
                swatch = f'<div class="legend-path" style="background: none; height: 0; border-top: 6px dashed {color}; box-shadow: none;"></div>'
            elif paper:
                swatch = f'<div class="legend-path" style="background-color: {color}; box-shadow: 0 0 0 1.5px #000;"></div>'
            else:
                swatch = f'<div class="legend-path" style="background-color: {color};"></div>'
            items.append(item(swatch, label))
        return "\n".join(items)

    def generate_html(self, output_path: Optional[str] = None) -> Optional[str]:
        live_labels = list(self.live_values)
        payload = json.dumps(
            {
                "start": self.start_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "stop": self._seconds(self.end_time),
                "trail": self.trail_seconds,
                "speed": self.playback_speed,
                "nodes": self._nodes_payload(),
                "edges": self._edges_payload(),
                "live": [self._text_samples(self.live_values[label]) for label in live_labels],
                "routes": self._routes_payload(),
                "chart": self._chart_payload(),
                "theme": self.theme,
                "panel": self.panel,
            }
        ).replace("</", "<\\/")
        panel_height = 320 if (self.time_series or self.highlighted_paths) else 210
        overlay = self.panel == "overlay"
        panel_classes = " ".join([self.panel] + (["collapsed"] if self.panel_collapsed else []))
        # Overlay: the globe takes the whole window, the panel floats over it.
        globe_height = "100%" if overlay else f"calc(100% - {panel_height}px)"
        chart_html = '<div class="panel-chart" id="chart"></div>' if self.time_series else ""

        counters = "".join(
            f'<div class="info-item"><div class="info-label">{html.escape(label)}s</div>'
            f'<div class="info-value" id="count-{direction}">0</div></div>'
            for direction, label in ((direction, self.LINK_LABELS[direction]) for direction in self._directions_in_use())
        )
        live_items = "".join(
            f'<div class="info-item live"><div class="info-label">{html.escape(label)}</div>'
            f'<div class="info-value" id="live-{index}">-</div></div>'
            for index, label in enumerate(live_labels)
        )

        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{html.escape(self.title)}</title>
    <script src="https://cdn.jsdelivr.net/npm/cesium@1.110.0/Build/Cesium/Cesium.js"></script>
    <link href="https://cdn.jsdelivr.net/npm/cesium@1.110.0/Build/Cesium/Widgets/widgets.css" rel="stylesheet">
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        html, body {{ width: 100%; height: 100%; font-family: Arial, sans-serif; background: {"#ffffff" if self.theme == "paper" else "#111"}; }}
        #cesiumContainer {{ width: 100%; height: {globe_height}; position: relative; overflow: hidden; }}
        body.panel-folded #cesiumContainer {{ height: calc(100% - 34px); }}
        #info-panel {{ background-color: #f0f0f0; color: #222; }}
        #info-panel.bottom {{ width: 100%; height: {panel_height}px; border-top: 2px solid #333; overflow-y: auto;
                              padding: 6px 20px 10px; }}
        #info-panel.bottom.collapsed {{ height: 34px; overflow: hidden; }}
        /* Overlay: compact card over the top-left of the globe, below the Save PNG button and above the
           clock widget. Resizable from its bottom-right corner. */
        #info-panel.overlay {{ position: absolute; top: 38px; left: 6px; z-index: 20; width: 500px;
                               max-width: calc(100% - 12px); max-height: calc(100% - 170px); min-width: 220px;
                               overflow: auto; resize: both; padding: 4px 10px 8px; border-radius: 6px;
                               background-color: rgba(240, 240, 240, 0.9); box-shadow: 0 2px 10px rgba(0, 0, 0, 0.35); }}
        #info-panel.overlay.collapsed {{ width: auto !important; height: auto !important; min-width: 0; resize: none;
                                         padding-bottom: 4px; }}
        #info-panel.collapsed .panel-body {{ display: none; }}
        .panel-header {{ display: flex; align-items: center; gap: 6px; cursor: pointer; user-select: none;
                         padding: 2px 0 4px; }}
        .panel-header h3 {{ font-size: 15px; margin: 0; }}
        .panel-toggle {{ font-size: 11px; color: #555; width: 12px; display: inline-block; transition: transform 0.15s; }}
        #info-panel.collapsed .panel-toggle {{ transform: rotate(-90deg); }}
        .panel-hint {{ font-size: 11px; color: #777; margin-left: auto; white-space: nowrap; }}
        #info-panel.overlay h3 {{ font-size: 13px; }}
        #info-panel.overlay .panel-grid {{ flex-direction: column; gap: 6px; flex-wrap: nowrap; }}
        #info-panel.overlay .panel-info, #info-panel.overlay .panel-chart {{ flex: none; width: 100%; }}
        #info-panel.overlay .panel-chart {{ padding: 4px 6px; }}
        #info-panel.overlay .color-legend {{ gap: 4px 12px; font-size: 11px; margin: 2px 0 6px; }}
        #info-panel.overlay .info-row {{ gap: 4px; margin-bottom: 4px; }}
        #info-panel.overlay .info-item {{ min-width: 0; padding: 2px 6px; }}
        #info-panel.overlay .info-label {{ font-size: 10px; }}
        #info-panel.overlay .info-value {{ font-size: 12px; margin-top: 0; }}
        #info-panel.overlay .chart-title {{ font-size: 12px; }}
        #info-panel.overlay .chart-legend {{ font-size: 11px; gap: 10px; }}
        .panel-grid {{ display: flex; gap: 16px; flex-wrap: wrap; align-items: flex-start; }}
        .panel-info {{ flex: 1 1 520px; min-width: 0; }}
        .panel-chart {{ flex: 1 1 460px; min-width: 0; position: relative; background: #fcfcfb; border-radius: 5px;
                        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1); padding: 8px 10px; color: #0b0b0b; }}
        .chart-title {{ font-weight: bold; font-size: 13px; }}
        .chart-legend {{ display: flex; gap: 14px; font-size: 12px; color: #52514e; margin: 4px 0 2px; }}
        .chart-legend span.swatch {{ display: inline-block; width: 14px; height: 3px; border-radius: 2px;
                                     vertical-align: middle; margin-right: 5px; }}
        .chart-tooltip {{ position: absolute; pointer-events: none; background: #ffffff; border: 1px solid #d9d8d4;
                          border-radius: 4px; padding: 5px 8px; font-size: 12px; color: #0b0b0b; display: none;
                          box-shadow: 0 2px 6px rgba(0, 0, 0, 0.15); white-space: nowrap; }}
        .chart-tooltip .row {{ display: flex; align-items: center; gap: 6px; font-variant-numeric: tabular-nums; }}
        .chart-tooltip .muted {{ color: #52514e; }}
        .legend-path {{ width: 22px; height: 7px; border-radius: 4px; box-shadow: 0 0 6px rgba(0, 0, 0, 0.25); }}
        .info-row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }}
        .info-item {{ min-width: 140px; padding: 5px 10px; background-color: white; border-radius: 5px;
                      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1); }}
        .info-item.live {{ border-left: 4px solid #FF4081; }}
        .info-label {{ font-weight: bold; color: #333; font-size: 12px; }}
        .info-value {{ color: #444; margin-top: 2px; font-variant-numeric: tabular-nums; }}
        .color-legend {{ display: flex; gap: 18px; flex-wrap: wrap; margin: 4px 0 8px; font-size: 13px; }}
        .legend-item {{ display: flex; align-items: center; gap: 6px; }}
        .legend-color {{ width: 14px; height: 14px; border-radius: 50%; border: 1px solid #333; }}
        .legend-line {{ width: 22px; height: 4px; border-radius: 2px; }}
    </style>
</head>
<body class="{"panel-folded" if self.panel_collapsed and not overlay else ""}">
    <div id="cesiumContainer"></div>
    <div id="info-panel" class="{panel_classes}">
        <div class="panel-header" id="panel-header" title="Click to show / hide the panel">
            <span class="panel-toggle">&#9660;</span><h3>{html.escape(self.title)}</h3>
            <span class="panel-hint">{"click to show / hide &middot; drag the corner to resize" if overlay else "click to show / hide"}</span>
        </div>
        <div class="panel-body">
        <div class="panel-grid">
            <div class="panel-info">
                <div class="color-legend">{self._legend_html()}</div>
                <div class="info-row">{live_items}</div>
                <div class="info-row">
                    <div class="info-item"><div class="info-label">Simulation time (UTC)</div><div class="info-value" id="sim-time">-</div></div>
                    {counters}
                </div>
            </div>
            {chart_html}
        </div>
        </div>
    </div>

    <script>
{self._viewer_js(animated=True)}
        var data = {payload};

        var start = Cesium.JulianDate.fromIso8601(data.start);
        var stop = Cesium.JulianDate.addSeconds(start, data.stop, new Cesium.JulianDate());
        var at = function (seconds) {{ return Cesium.JulianDate.addSeconds(start, seconds, new Cesium.JulianDate()); }};
        var secondsAt = function (time) {{ return Cesium.JulianDate.secondsDifference(time, start); }};

        // Latest [seconds, text] sample at or before `seconds` (samples sorted by time).
        var latest = function (samples, seconds, fallback) {{
            var low = 0, high = samples.length - 1, found = -1;
            while (low <= high) {{
                var middle = (low + high) >> 1;
                if (samples[middle][0] <= seconds) {{ found = middle; low = middle + 1; }} else {{ high = middle - 1; }}
            }}
            return found < 0 ? fallback : samples[found][1];
        }};

        viewer.clock.startTime = start.clone();
        viewer.clock.stopTime = stop.clone();
        viewer.clock.currentTime = start.clone();
        viewer.clock.clockRange = Cesium.ClockRange.LOOP_STOP;
        viewer.clock.multiplier = data.speed;
        viewer.clock.shouldAnimate = true;
        viewer.timeline.zoomTo(start, stop);
        viewer.camera.setView({{ destination: Cesium.Cartesian3.fromDegrees(0, 30, 30000000) }});

        // Paper theme: shapes readable in black and white (▲ ascending, ▼ descending, ■ ground station).
        var paper = data.theme === "paper";
        var shapeCache = {{}};
        function shapeImage(shape, color, size) {{
            var key = shape + color + size;
            if (shapeCache[key]) {{ return shapeCache[key]; }}
            var scale = 3, side = Math.max(6, Math.round(size)) * scale, margin = 1.5 * scale;
            var canvas = document.createElement("canvas");
            canvas.width = canvas.height = side;
            var context = canvas.getContext("2d");
            context.beginPath();
            if (shape === "up") {{
                context.moveTo(side / 2, margin); context.lineTo(side - margin, side - margin); context.lineTo(margin, side - margin);
            }} else if (shape === "down") {{
                context.moveTo(margin, margin); context.lineTo(side - margin, margin); context.lineTo(side / 2, side - margin);
            }} else {{
                context.rect(margin, margin, side - 2 * margin, side - 2 * margin);
            }}
            context.closePath();
            context.fillStyle = color;
            context.fill();
            context.lineWidth = 1.2 * scale;
            context.strokeStyle = "#000000";
            context.stroke();
            shapeCache[key] = canvas.toDataURL("image/png");
            return shapeCache[key];
        }}

        // Nodes: one sampled position per recorded tick, interpolated in between.
        var positions = {{}};
        data.nodes.forEach(function (node) {{
            var position;
            if (node.static) {{
                position = new Cesium.ConstantPositionProperty(
                    Cesium.Cartesian3.fromDegrees(node.samples[1], node.samples[2], node.samples[3])
                );
            }} else {{
                position = new Cesium.SampledPositionProperty();
                position.setInterpolationOptions({{
                    interpolationDegree: 3,
                    interpolationAlgorithm: Cesium.LagrangePolynomialApproximation
                }});
                for (var i = 0; i < node.samples.length; i += 4) {{
                    position.addSample(
                        at(node.samples[i]),
                        Cesium.Cartesian3.fromDegrees(node.samples[i + 1], node.samples[i + 2], node.samples[i + 3])
                    );
                }}
            }}
            positions[node.id] = position;
            // One value per orbital phase interval: ascending, then descending...
            function phaseProperty(valueOf) {{
                var property = new Cesium.TimeIntervalCollectionProperty();
                node.phases.forEach(function (phase, index) {{
                    var next = index + 1 < node.phases.length ? node.phases[index + 1][0] : data.stop;
                    property.intervals.addInterval(new Cesium.TimeInterval({{
                        start: at(index === 0 ? 0 : phase[0]), stop: at(Math.max(next, phase[0])),
                        isStopIncluded: index + 1 === node.phases.length,
                        data: valueOf(phase[1])
                    }}));
                }});
                return property;
            }}
            function phaseColor(alpha) {{
                return phaseProperty(function (ascending) {{
                    return Cesium.Color.fromCssColorString(ascending ? node.ascending : node.descending).withAlpha(alpha);
                }});
            }}
            var color = phaseColor(1.0);
            var ground = node.static || node.kind === "ground";
            var shapeSize = Math.round(node.size * (ground ? 1.0 : 1.3));
            var billboard = !paper ? undefined : {{
                image: ground ? shapeImage("square", node.ascending, shapeSize) : phaseProperty(function (ascending) {{
                    return shapeImage(ascending ? "up" : "down", ascending ? node.ascending : node.descending, shapeSize);
                }}),
                width: shapeSize, height: shapeSize,
                verticalOrigin: Cesium.VerticalOrigin.CENTER, horizontalOrigin: Cesium.HorizontalOrigin.CENTER
            }};
            var labelText = node.labels.length === 0 ? node.name : new Cesium.CallbackProperty(function (time) {{
                return latest(node.labels, secondsAt(time), node.name);
            }}, false);
            viewer.entities.add({{
                id: "node_" + node.id,
                name: node.group + ": " + node.name,
                description: node.description,
                position: position,
                point: paper ? undefined : {{
                    pixelSize: node.size, color: color,
                    outlineColor: node.static ? Cesium.Color.WHITE : Cesium.Color.BLACK, outlineWidth: node.static ? 2 : 1
                }},
                billboard: billboard,
                path: node.static || !data.trail ? undefined
                    : {{ leadTime: 0, trailTime: data.trail, width: 1, material: new Cesium.ColorMaterialProperty(phaseColor(0.35)) }},
                label: {{
                    text: labelText,
                    font: node.labels.length || node.static ? (paper ? "bold 14px sans-serif" : "bold 12px sans-serif")
                        : (paper ? "12px sans-serif" : "11px sans-serif"),
                    fillColor: paper ? Cesium.Color.BLACK : Cesium.Color.WHITE,
                    outlineColor: paper ? Cesium.Color.WHITE : Cesium.Color.BLACK, outlineWidth: paper ? 3 : 2,
                    style: Cesium.LabelStyle.FILL_AND_OUTLINE, showBackground: node.labels.length > 0,
                    backgroundColor: paper ? new Cesium.Color(1, 1, 1, 0.85) : new Cesium.Color(0.1, 0.1, 0.1, 0.6),
                    pixelOffset: new Cesium.Cartesian2(node.offset[0], node.offset[1]),
                    distanceDisplayCondition: node.labels.length || node.static ? undefined
                        : new Cesium.DistanceDisplayCondition(0, 12000000)
                }}
            }});
        }});

        // Links: shown only while they exist, their ends follow both nodes.
        var highlightedDirections = {{ inter_shell: true, ground: true }};
        function edgeMaterial(edge, highlighted) {{
            var alpha = paper ? (data.routes.length ? 0.5 : 0.9) : (highlighted ? 1.0 : 0.6) * (data.routes.length ? 0.45 : 1.0);
            var color = Cesium.Color.fromCssColorString(edge.color).withAlpha(alpha);
            // Paper theme: dashed ground links, told apart from the ISLs without color.
            return paper && edge.direction === "ground"
                ? new Cesium.PolylineDashMaterialProperty({{ color: color, dashLength: 12 }}) : color;
        }}
        data.edges.forEach(function (edge, index) {{
            if (!positions[edge.a] || !positions[edge.b]) {{ return; }}
            var availability = new Cesium.TimeIntervalCollection(edge.intervals.map(function (interval) {{
                return new Cesium.TimeInterval({{ start: at(interval[0]), stop: at(interval[1]) }});
            }}));
            var highlighted = edge.direction in highlightedDirections;
            viewer.entities.add({{
                id: "edge_" + index,
                name: edge.direction + " link " + edge.a + " <-> " + edge.b,
                description: edge.description,
                availability: availability,
                polyline: {{
                    positions: new Cesium.PositionPropertyArray([positions[edge.a], positions[edge.b]]),
                    width: edge.width,
                    arcType: Cesium.ArcType.NONE,
                    material: edgeMaterial(edge, highlighted)
                }}
            }});
        }});

        // Highlighted paths: each hop glows in the path color while it is part of the path.
        data.routes.forEach(function (route, routeIndex) {{
            var color = Cesium.Color.fromCssColorString(route.color);
            route.hops.forEach(function (hop, hopIndex) {{
                if (!positions[hop.a] || !positions[hop.b]) {{ return; }}
                viewer.entities.add({{
                    id: "route_" + routeIndex + "_" + hopIndex,
                    name: route.label,
                    availability: new Cesium.TimeIntervalCollection(hop.intervals.map(function (interval) {{
                        return new Cesium.TimeInterval({{ start: at(interval[0]), stop: at(interval[1]) }});
                    }})),
                    polyline: {{
                        positions: new Cesium.PositionPropertyArray([positions[hop.a], positions[hop.b]]),
                        width: route.width,
                        arcType: Cesium.ArcType.NONE,
                        material: !paper
                            ? new Cesium.PolylineGlowMaterialProperty({{ glowPower: 0.25, color: color.withAlpha(0.95) }})
                            : routeIndex === 0
                                ? new Cesium.PolylineOutlineMaterialProperty({{ color: color, outlineColor: Cesium.Color.BLACK, outlineWidth: 1.5 }})
                                : new Cesium.PolylineDashMaterialProperty({{ color: color, dashLength: 18 }})
                    }}
                }});
            }});
        }});

        // Latency chart: SVG line chart, cursor on the clock, hover readout, click to seek.
        var chart = (function () {{
            if (!data.chart) {{ return null; }}
            var container = document.getElementById("chart");
            var svgNS = "http://www.w3.org/2000/svg";
            var ink = {{ primary: "#0b0b0b", secondary: "#52514e", grid: "#e6e5e1", surface: "#fcfcfb" }};
            function swatchStyle(series) {{
                return series.dash ? "background:none;height:0;border-top:3px dashed " + series.color : "background:" + series.color;
            }}
            var height = data.panel === "overlay" ? 150 : 200, margin = {{ left: 44, right: 124, top: 10, bottom: 22 }};
            var tooltip = document.createElement("div");
            tooltip.className = "chart-tooltip";
            var state = {{}};

            var valueAt = function (points, seconds) {{
                var value = latest(points, seconds, null);
                return value;
            }};
            var clock = function (seconds) {{
                return Cesium.JulianDate.toIso8601(at(seconds), 0).slice(11, 16);
            }};
            var niceStep = function (raw) {{
                var power = Math.pow(10, Math.floor(Math.log10(raw)));
                var unit = raw / power;
                return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power;
            }};
            var element = function (name, attributes, parent) {{
                var node = document.createElementNS(svgNS, name);
                Object.keys(attributes).forEach(function (key) {{ node.setAttribute(key, attributes[key]); }});
                parent.appendChild(node);
                return node;
            }};

            function draw() {{
                container.innerHTML = "";
                var title = document.createElement("div");
                title.className = "chart-title";
                title.textContent = data.chart.title;
                container.appendChild(title);
                var legend = document.createElement("div");
                legend.className = "chart-legend";
                data.chart.series.forEach(function (series) {{
                    var item = document.createElement("div");
                    item.innerHTML = '<span class="swatch" style="' + swatchStyle(series) + '"></span>';
                    item.appendChild(document.createTextNode(series.label));
                    legend.appendChild(item);
                }});
                container.appendChild(legend);

                var width = Math.max(240, container.clientWidth - 20);
                var innerWidth = width - margin.left - margin.right;
                var innerHeight = height - margin.top - margin.bottom;
                var maximum = 0;
                data.chart.series.forEach(function (series) {{
                    series.points.forEach(function (point) {{ if (point[1] !== null) {{ maximum = Math.max(maximum, point[1]); }} }});
                }});
                var yStep = niceStep(Math.max(maximum, 1) / 4);
                var yMax = Math.ceil(maximum / yStep) * yStep || yStep;
                var x = function (seconds) {{ return margin.left + seconds / data.stop * innerWidth; }};
                var y = function (value) {{ return margin.top + innerHeight - value / yMax * innerHeight; }};

                var svg = element("svg", {{ width: width, height: height, role: "img",
                    "aria-label": data.chart.title }}, container);
                for (var tick = 0; tick <= yMax + 1e-9; tick += yStep) {{
                    element("line", {{ x1: margin.left, x2: margin.left + innerWidth, y1: y(tick), y2: y(tick),
                        stroke: ink.grid, "stroke-width": 1 }}, svg);
                    element("text", {{ x: margin.left - 6, y: y(tick) + 4, "text-anchor": "end", "font-size": 11,
                        fill: ink.secondary }}, svg).textContent = tick + (tick === yMax ? " " + data.chart.unit : "");
                }}
                var xStep = [300, 600, 900, 1800, 3600, 7200].find(function (step) {{ return data.stop / step <= 6; }}) || 7200;
                for (var seconds = 0; seconds <= data.stop + 1e-9; seconds += xStep) {{
                    element("text", {{ x: x(seconds), y: height - 6, "text-anchor": "middle", "font-size": 11,
                        fill: ink.secondary }}, svg).textContent = clock(seconds);
                }}

                var ends = [];
                data.chart.series.forEach(function (series) {{
                    var path = "", drawing = false, last = null;
                    series.points.forEach(function (point) {{
                        if (point[1] === null) {{ drawing = false; return; }}
                        path += (drawing ? "L" : "M") + x(point[0]).toFixed(1) + " " + y(point[1]).toFixed(1);
                        drawing = true;
                        last = point;
                    }});
                    element("path", {{ d: path, fill: "none", stroke: series.color, "stroke-width": 2,
                        "stroke-dasharray": series.dash || "none",
                        "stroke-linejoin": "round", "stroke-linecap": "round" }}, svg);
                    if (last) {{ ends.push({{ series: series, point: last }}); }}
                }});
                // Direct labels at the end of each line, pushed apart when they collide.
                ends.sort(function (a, b) {{ return y(a.point[1]) - y(b.point[1]); }});
                var previous = -Infinity;
                ends.forEach(function (end) {{
                    var labelY = Math.max(y(end.point[1]) + 4, previous + 14);
                    previous = labelY;
                    element("circle", {{ cx: x(end.point[0]), cy: y(end.point[1]), r: 4, fill: end.series.color,
                        stroke: ink.surface, "stroke-width": 2 }}, svg);
                    element("text", {{ x: margin.left + innerWidth + 8, y: labelY, "font-size": 11,
                        fill: ink.secondary }}, svg).textContent = end.series.label;
                }});

                var cursor = element("line", {{ y1: margin.top, y2: margin.top + innerHeight, stroke: ink.primary,
                    "stroke-width": 1, "stroke-opacity": 0.55 }}, svg);
                var cursorDots = data.chart.series.map(function (series) {{
                    return element("circle", {{ r: 4, fill: series.color, stroke: ink.surface, "stroke-width": 2 }}, svg);
                }});
                var hoverLine = element("line", {{ y1: margin.top, y2: margin.top + innerHeight, stroke: ink.secondary,
                    "stroke-width": 1, "stroke-dasharray": "3 3", visibility: "hidden" }}, svg);
                var hitArea = element("rect", {{ x: margin.left, y: margin.top, width: innerWidth, height: innerHeight,
                    fill: "transparent", style: "cursor: pointer" }}, svg);
                container.appendChild(tooltip);

                var secondsFromEvent = function (event) {{
                    var box = svg.getBoundingClientRect();
                    var seconds = (event.clientX - box.left - margin.left) / innerWidth * data.stop;
                    return Math.min(Math.max(seconds, 0), data.stop);
                }};
                hitArea.addEventListener("mousemove", function (event) {{
                    var seconds = secondsFromEvent(event);
                    hoverLine.setAttribute("x1", x(seconds));
                    hoverLine.setAttribute("x2", x(seconds));
                    hoverLine.setAttribute("visibility", "visible");
                    var rows = data.chart.series.map(function (series) {{
                        var value = valueAt(series.points, seconds);
                        return '<div class="row"><span class="swatch" style="display:inline-block;width:10px;height:3px;'
                            + 'border-radius:2px;' + swatchStyle(series) + '"></span><span>' + series.label
                            + '</span><b>' + (value === null ? "no path" : value.toFixed(2) + " " + data.chart.unit)
                            + '</b></div>';
                    }});
                    tooltip.innerHTML = '<div class="muted">' + clock(seconds) + " UTC</div>" + rows.join("");
                    tooltip.style.display = "block";
                    var box = container.getBoundingClientRect();
                    var left = event.clientX - box.left + 14;
                    if (left + tooltip.offsetWidth > box.width) {{ left = event.clientX - box.left - tooltip.offsetWidth - 14; }}
                    tooltip.style.left = left + "px";
                    tooltip.style.top = (event.clientY - box.top - 10) + "px";
                }});
                hitArea.addEventListener("mouseleave", function () {{
                    tooltip.style.display = "none";
                    hoverLine.setAttribute("visibility", "hidden");
                }});
                hitArea.addEventListener("click", function (event) {{
                    viewer.clock.currentTime = at(secondsFromEvent(event));
                }});

                state = {{ x: x, y: y, cursor: cursor, cursorDots: cursorDots }};
                if (lastSecond !== null) {{ update(lastSecond); }}
            }}

            function update(seconds) {{
                if (!state.cursor) {{ return; }}
                state.cursor.setAttribute("x1", state.x(seconds));
                state.cursor.setAttribute("x2", state.x(seconds));
                data.chart.series.forEach(function (series, index) {{
                    var value = valueAt(series.points, seconds);
                    var dot = state.cursorDots[index];
                    dot.setAttribute("visibility", value === null ? "hidden" : "visible");
                    if (value !== null) {{
                        dot.setAttribute("cx", state.x(seconds));
                        dot.setAttribute("cy", state.y(value));
                    }}
                }});
            }}

            // Redraw when the chart changes width: window resized, panel resized or unfolded.
            var drawnWidth = null;
            var redraw = function () {{
                if (!container.clientWidth || container.clientWidth === drawnWidth) {{ return; }}
                drawnWidth = container.clientWidth;
                draw();
            }};
            if (window.ResizeObserver) {{ new ResizeObserver(redraw).observe(container); }}
            window.addEventListener("resize", redraw);
            return {{ draw: redraw, update: update }};
        }})();

        // Live panel: link counters and live values at the current time.
        var lastSecond = null;
        viewer.clock.onTick.addEventListener(function (clock) {{
            var seconds = Math.floor(secondsAt(clock.currentTime));
            if (seconds === lastSecond) {{ return; }}
            lastSecond = seconds;
            document.getElementById("sim-time").textContent =
                Cesium.JulianDate.toIso8601(clock.currentTime, 0).replace("T", " ").replace("Z", "");
            var counts = {{}};
            data.edges.forEach(function (edge) {{
                var alive = edge.intervals.some(function (interval) {{
                    return interval[0] <= seconds && seconds < interval[1];
                }});
                if (alive) {{ counts[edge.direction] = (counts[edge.direction] || 0) + 1; }}
            }});
            document.querySelectorAll("[id^='count-']").forEach(function (element) {{
                element.textContent = counts[element.id.slice(6)] || 0;
            }});
            if (chart) {{ chart.update(seconds); }}
            data.live.forEach(function (samples, index) {{
                document.getElementById("live-" + index).textContent = latest(samples, seconds, "-");
            }});
        }});
        if (chart) {{ chart.draw(); }}

        // Fold / unfold the info panel from its title bar.
        document.getElementById("panel-header").addEventListener("click", function () {{
            var panel = document.getElementById("info-panel");
            var folded = panel.classList.toggle("collapsed");
            if (data.panel === "bottom") {{ document.body.classList.toggle("panel-folded", folded); }}
            if (!folded && chart) {{ chart.draw(); }}
        }});
    </script>
</body>
</html>
"""
        if output_path:
            output_file = pathlib.Path(output_path)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(html_content)
            print(f"Animated Cesium HTML file generated: {output_file}")
            return None
        return html_content


def create_cesium_graph_visualization(
    graph: nx.Graph,
    output_path: str,
    title: str = "Network Graph Visualization"
) -> None:
    """
    Convenience function to create a Cesium HTML visualization from a networkX graph.
    
    Args:
        graph: A networkX graph with node attributes including 'position'
        output_path: Path where to save the HTML file
        title: Title for the visualization
        
    Example:
        >>> create_cesium_graph_visualization(G_only_sso, "output/graph_visualization.html")
    """
    visualizer = CesiumGraphVisualizer(graph, title)
    visualizer.generate_html(output_path)


def main():
    """
    Main entry point for command-line usage.
    
    Usage:
        python cesium_graph_visualizer.py --input graph.json --output output.html
    """
    import argparse
    import sys
    
    parser = argparse.ArgumentParser(
        description="Convert a NetworkX JSON graph to a Cesium visualization.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python cesium_graph_visualizer.py --input graph.json --output visualization.html
  python cesium_graph_visualizer.py -i network.json -o cesium_output.html -t "My Network"
        """
    )
    
    parser.add_argument(
        "--input", "-i",
        type=str,
        required=True,
        help="Path to the NetworkX JSON graph file"
    )
    
    parser.add_argument(
        "--output", "-o",
        type=str,
        required=True,
        help="Path where to save the Cesium HTML visualization"
    )
    
    parser.add_argument(
        "--title", "-t",
        type=str,
        default="Network Graph Visualization",
        help="Title for the visualization (default: 'Network Graph Visualization')"
    )
    
    args = parser.parse_args()
    
    try:
        # Load the NetworkX graph from JSON file
        input_path = pathlib.Path(args.input)
        
        if not input_path.exists():
            print(f"Error: Input file '{args.input}' not found", file=sys.stderr)
            sys.exit(1)
        
        print(f"Loading graph from: {args.input}")
        with open(input_path, 'r') as f:
            graph_data = json.load(f)
        
        # Convert JSON to NetworkX graph
        graph = nx.node_link_graph(graph_data)
        print(f"Graph loaded successfully: {graph.number_of_nodes()} nodes, {graph.number_of_edges()} edges")
        
        # Generate Cesium visualization
        output_path = pathlib.Path(args.output)
        print(f"Generating Cesium visualization...")
        create_cesium_graph_visualization(graph, str(output_path), args.title)
        
        print(f"Successfully generated: {output_path}")
        
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON file - {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
