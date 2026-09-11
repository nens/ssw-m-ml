import sqlite3
from pathlib import Path


def _interpolate_orange_to_red(steps: int, idx: int) -> str:
	"""Return an RGBA color on an orange->red ramp."""
	start = (243, 156, 18)
	end = (255, 40, 40)
	if steps <= 1:
		ratio = 1.0
	else:
		ratio = idx / (steps - 1)
	r = int(start[0] + (end[0] - start[0]) * ratio)
	g = int(start[1] + (end[1] - start[1]) * ratio)
	b = int(start[2] + (end[2] - start[2]) * ratio)
	return f"{r},{g},{b},220"


def _build_qgis_count_ramp_qml(max_count: int) -> str:
	"""
	Build a rule-based QGIS style:
		- count = 0 is hidden (no matching rule)
		- count > 0 is shown in an orange->red ramp.
	"""
	if max_count <= 0:
		max_count = 1

	class_count = min(5, max_count)
	step_width = max(1, (max_count + class_count - 1) // class_count)

	rules_xml: list[str] = []
	symbols_xml: list[str] = []

	lower = 1
	for idx in range(class_count):
		upper = min(max_count, lower + step_width - 1)
		color = _interpolate_orange_to_red(class_count, idx)
		label = f"{lower}" if lower == upper else f"{lower} - {upper}"

		rules_xml.append(
			f"    <rule symbol=\"{idx}\" label=\"{label}\" filter=\"&quot;count&quot; &gt;= {lower} AND &quot;count&quot; &lt;= {upper}\"/>"
		)
		symbols_xml.append(
			f"""      <symbol name=\"{idx}\" type=\"marker\" alpha=\"1\" clip_to_extent=\"1\" force_rhr=\"0\">
	<layer class=\"SimpleMarker\" enabled=\"1\" locked=\"0\" pass=\"0\">
	  <Option type=\"Map\">
	    <Option name=\"name\" type=\"QString\" value=\"circle\"/>
	    <Option name=\"color\" type=\"QString\" value=\"{color}\"/>
	    <Option name=\"outline_color\" type=\"QString\" value=\"35,35,35,255\"/>
	    <Option name=\"outline_width\" type=\"QString\" value=\"0.2\"/>
	    <Option name=\"size\" type=\"QString\" value=\"1.8\"/>
	    <Option name=\"size_unit\" type=\"QString\" value=\"MM\"/>
	  </Option>
	</layer>
      </symbol>"""
		)

		lower = upper + 1
		if lower > max_count:
			break

	rules_joined = "\n".join(rules_xml)
	symbols_joined = "\n".join(symbols_xml)

	return f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<qgis version=\"3.34.0\" styleCategories=\"Symbology\">
  <renderer-v2 type=\"RuleRenderer\" symbollevels=\"0\" forceraster=\"0\" enableorderby=\"0\">
    <rules>
{rules_joined}
    </rules>
    <symbols>
{symbols_joined}
    </symbols>
  </renderer-v2>
</qgis>
"""


def _build_qgis_no_node_count_qml() -> str:
	"""
	Build a rule-based QGIS style for layers with no positive counts.
	The rule label communicates that there are no counted nodes and matches no features.
	"""
	return """<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<qgis version=\"3.34.0\" styleCategories=\"Symbology\">
	<renderer-v2 type=\"RuleRenderer\" symbollevels=\"0\" forceraster=\"0\" enableorderby=\"0\">
		<rules>
		<rule symbol=\"0\" label=\"no node count\" filter=\"&quot;count&quot; &lt; 0\"/>
		</rules>
		<symbols>
			<symbol name=\"0\" type=\"marker\" alpha=\"1\" clip_to_extent=\"1\" force_rhr=\"0\">
				<layer class=\"SimpleMarker\" enabled=\"1\" locked=\"0\" pass=\"0\">
					<Option type=\"Map\">
						<Option name=\"name\" type=\"QString\" value=\"circle\"/>
						<Option name=\"color\" type=\"QString\" value=\"160,160,160,180\"/>
						<Option name=\"outline_color\" type=\"QString\" value=\"90,90,90,255\"/>
						<Option name=\"outline_width\" type=\"QString\" value=\"0.2\"/>
						<Option name=\"size\" type=\"QString\" value=\"1.8\"/>
						<Option name=\"size_unit\" type=\"QString\" value=\"MM\"/>
					</Option>
				</layer>
			</symbol>
		</symbols>
	</renderer-v2>
</qgis>
"""


def _build_qgis_volume_error_qml(threshold: float, status: str) -> str:
    """Build a categorized QGIS style: only the matching category (ok/warning) is shown in the legend.
		NOTE: all identation is with spaces for QGIS to read xml correctly, tabs will break it.
	"""
    ok_render = "true" if status == "ok" else "false"
    warn_render = "true" if status == "warning" else "false"
    label_bg_colour = "60,179,113,255" if status == "ok" else "255,175,175,255"

    return f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<qgis version=\"3.34.0\" styleCategories=\"Symbology|Labeling\">
  <renderer-v2 type="categorizedSymbol" attr="status" symbollevels="0" forceraster="0" enableorderby="0">
    <categories>
      <category value="ok" label="Volume error \u2264{threshold}%" render="{ok_render}" symbol="0"/>
      <category value="warning" label="Volume error &gt;{threshold}%" render="{warn_render}" symbol="1"/>
    </categories>
    <symbols>
      <symbol name="0" type="marker" alpha="1" clip_to_extent="1" force_rhr="0">
        <layer class="SimpleMarker" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="name" type="QString" value="star"/>
            <Option name="color" type="QString" value="34,139,34,220"/>
            <Option name="outline_color" type="QString" value="35,35,35,255"/>
            <Option name="outline_width" type="QString" value="0.2"/>
            <Option name="size" type="QString" value="3.0"/>
            <Option name="size_unit" type="QString" value="MM"/>
          </Option>
        </layer>
      </symbol>
      <symbol name="1" type="marker" alpha="1" clip_to_extent="1" force_rhr="0">
        <layer class="SimpleMarker" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="name" type="QString" value="star"/>
            <Option name="color" type="QString" value="220,20,20,220"/>
            <Option name="outline_color" type="QString" value="35,35,35,255"/>
            <Option name="outline_width" type="QString" value="0.2"/>
            <Option name="size" type="QString" value="3.0"/>
            <Option name="size_unit" type="QString" value="MM"/>
          </Option>
        </layer>
      </symbol>
    </symbols>
  </renderer-v2>
  <labeling type="simple">
    <settings calloutType="simple">
      <text-style fieldName="round(&quot;volume_error_pct&quot;, 2) || '%'" isExpression="1"
        fontSize="8" fontFamily="Arial" namedStyle="Regular"
        textColor="50,50,50,255" textOpacity="1"
        fontWeight="50" fontItalic="0" fontUnderline="0" fontStrikethrough="0"
        fontLetterSpacing="0" fontWordSpacing="0" fontCapitals="0"
        fontSizeUnit="Point" fontSizeMapUnitScale="3x:0,0,0,0,0,0"
        blendMode="0" multilineHeight="1" textOrientation="horizontal"
        previewBkgrdColor="255,255,255,255" useSubstitutions="0" allowHtml="0"/>
      <text-format wrapChar="" autoWrapLength="0" useMaxLineLengthForAutoWrap="1"
        addDirectionSymbol="0" leftDirectionSymbol="&lt;" rightDirectionSymbol="&gt;"
        reverseDirectionSymbol="0" placeDirectionSymbol="0"
        decimals="3" plussign="0" multilineAlign="3"/>
      <placement placement="0" quadOffset="4"
        dist="2" distUnits="MM" distMapUnitScale="3x:0,0,0,0,0,0"
        xOffset="0" yOffset="0" offsetUnits="MM"
        angleOffset="0" preserveRotation="1" priority="5"
        overlapHandling="PreventOverlap" layerType="PointLayer"/>
      <rendering drawLabels="1" scaleVisibility="0"
        obstacle="1" obstacleFactor="1" obstacleType="0"
        zIndex="0" fontLimitPixelSize="0" fontMinPixelSize="3" fontMaxPixelSize="10000"
        upsidedownLabels="0" displayAll="0" maxNumLabels="2000" minFeatureSize="0"/>
	  <text-buffer bufferDraw="1" bufferSize="1" bufferSizeUnits="MM" bufferOpacity="1" 
        bufferColor="{label_bg_colour}" bufferBlendMode="0" joinStyle="64" 
        bufferNoFill="0" bufferSizeMapUnitScale="3x:0,0,0,0,0,0"/>
    </settings>
  </labeling>
</qgis>
"""


def apply_volume_error_style_to_gpkg(gpkg_path: Path, layer_name: str, threshold: float, status: str) -> None:
	"""Write a green/red categorized QGIS style for the volume error layer."""
	with sqlite3.connect(gpkg_path) as conn:
		conn.execute(
			"""
			CREATE TABLE IF NOT EXISTS layer_styles (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				f_table_catalog TEXT,
				f_table_schema TEXT,
				f_table_name TEXT NOT NULL,
				f_geometry_column TEXT NOT NULL,
				styleName TEXT NOT NULL,
				styleQML TEXT,
				styleSLD TEXT,
				useAsDefault INTEGER,
				description TEXT,
				owner TEXT,
				ui TEXT,
				update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
			)
			"""
		)
		row = conn.execute(
			"SELECT column_name FROM gpkg_geometry_columns WHERE table_name = ?",
			(layer_name,),
		).fetchone()
		geom_col = row[0] if row else "geometry"

		conn.execute(
			"DELETE FROM layer_styles WHERE f_table_name = ? AND styleName = 'default'",
			(layer_name,),
		)
		conn.execute(
			"""
			INSERT INTO layer_styles (
				f_table_catalog, f_table_schema, f_table_name, f_geometry_column,
				styleName, styleQML, styleSLD, useAsDefault, description, owner, ui
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
			""",
			(
				"", "", layer_name, geom_col, "default",
				_build_qgis_volume_error_qml(threshold, status), "", 1,
				"Volume error style added by sim_logging_reader.py", "", "",
			),
		)
		conn.commit()


def _build_qgis_matrix_crash_qml() -> str:
	"""Build a single-symbol QGIS style rendering a red '!' character marker with a red label."""
	return """<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<qgis version=\"3.34.0\" styleCategories=\"Symbology|Labeling\">
  <renderer-v2 type=\"singleSymbol\" symbollevels=\"0\" forceraster=\"0\" enableorderby=\"0\">
    <symbols>
      <symbol name=\"0\" type=\"marker\" alpha=\"1\" clip_to_extent=\"1\" force_rhr=\"0\">
        <layer class=\"FontMarker\" enabled=\"1\" locked=\"0\" pass=\"0\">
          <Option type=\"Map\">
            <Option name=\"chr\" type=\"QString\" value=\"!\"/>
            <Option name=\"color\" type=\"QString\" value=\"220,20,20,255\"/>
            <Option name=\"font\" type=\"QString\" value=\"Arial\"/>
            <Option name=\"font_style\" type=\"QString\" value=\"Bold\"/>
            <Option name=\"outline_color\" type=\"QString\" value=\"0,0,0,255\"/>
            <Option name=\"outline_width\" type=\"QString\" value=\"0.2\"/>
            <Option name=\"size\" type=\"QString\" value=\"6\"/>
            <Option name=\"size_unit\" type=\"QString\" value=\"MM\"/>
          </Option>
        </layer>
      </symbol>
    </symbols>
  </renderer-v2>
  <labeling type=\"simple\">
    <settings calloutType=\"simple\">
      <text-style fieldName=\"'matrix crash log at calc node ' || &quot;calculation_node_id&quot;\" isExpression=\"1\"
        fontSize=\"9\" fontFamily=\"Arial\" namedStyle=\"Bold\" fontWeight=\"75\"
        textColor=\"220,20,20,255\" textOpacity=\"1\"
        fontItalic=\"0\" fontUnderline=\"0\" fontStrikethrough=\"0\"
        fontLetterSpacing=\"0\" fontWordSpacing=\"0\" fontCapitals=\"0\"
        fontSizeUnit=\"Point\" fontSizeMapUnitScale=\"3x:0,0,0,0,0,0\"
        blendMode=\"0\" multilineHeight=\"1\" textOrientation=\"horizontal\"
        previewBkgrdColor=\"255,255,255,255\" useSubstitutions=\"0\" allowHtml=\"0\"/>
      <text-format wrapChar=\"\" autoWrapLength=\"0\" useMaxLineLengthForAutoWrap=\"1\"
        addDirectionSymbol=\"0\" leftDirectionSymbol=\"&lt;\" rightDirectionSymbol=\"&gt;\"
        reverseDirectionSymbol=\"0\" placeDirectionSymbol=\"0\"
        decimals=\"3\" plussign=\"0\" multilineAlign=\"3\"/>
      <placement placement=\"0\" quadOffset=\"4\"
        dist=\"2\" distUnits=\"MM\" distMapUnitScale=\"3x:0,0,0,0,0,0\"
        xOffset=\"0\" yOffset=\"0\" offsetUnits=\"MM\"
        angleOffset=\"0\" preserveRotation=\"1\" priority=\"5\"
        overlapHandling=\"PreventOverlap\" layerType=\"PointLayer\"/>
      <rendering drawLabels=\"1\" scaleVisibility=\"0\"
        obstacle=\"1\" obstacleFactor=\"1\" obstacleType=\"0\"
        zIndex=\"0\" fontLimitPixelSize=\"0\" fontMinPixelSize=\"3\" fontMaxPixelSize=\"10000\"
        upsidedownLabels=\"0\" displayAll=\"0\" maxNumLabels=\"2000\" minFeatureSize=\"0\"/>
    </settings>
  </labeling>
</qgis>
"""


def apply_matrix_crash_style_to_gpkg(gpkg_path: Path, layer_name: str) -> None:
	"""Write a red '!' marker QGIS style for the matrix_crash layer."""
	with sqlite3.connect(gpkg_path) as conn:
		conn.execute(
			"""
			CREATE TABLE IF NOT EXISTS layer_styles (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				f_table_catalog TEXT,
				f_table_schema TEXT,
				f_table_name TEXT NOT NULL,
				f_geometry_column TEXT NOT NULL,
				styleName TEXT NOT NULL,
				styleQML TEXT,
				styleSLD TEXT,
				useAsDefault INTEGER,
				description TEXT,
				owner TEXT,
				ui TEXT,
				update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
			)
			"""
		)
		row = conn.execute(
			"SELECT column_name FROM gpkg_geometry_columns WHERE table_name = ?",
			(layer_name,),
		).fetchone()
		geom_col = row[0] if row else "geometry"

		conn.execute(
			"DELETE FROM layer_styles WHERE f_table_name = ? AND styleName = 'default'",
			(layer_name,),
		)
		conn.execute(
			"""
			INSERT INTO layer_styles (
				f_table_catalog, f_table_schema, f_table_name, f_geometry_column,
				styleName, styleQML, styleSLD, useAsDefault, description, owner, ui
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
			""",
			(
				"", "", layer_name, geom_col, "default",
				_build_qgis_matrix_crash_qml(), "", 1,
				"Matrix crash style added by sim_logging_reader.py", "", "",
			),
		)
		conn.commit()


def apply_qgis_styles_to_gpkg(gpkg_path: Path, layer_names: list[str]) -> None:
	"""Write default QGIS styles to the GeoPackage for each exported layer."""
	with sqlite3.connect(gpkg_path) as conn:
		conn.execute(
			"""
			CREATE TABLE IF NOT EXISTS layer_styles (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				f_table_catalog TEXT,
				f_table_schema TEXT,
				f_table_name TEXT NOT NULL,
				f_geometry_column TEXT NOT NULL,
				styleName TEXT NOT NULL,
				styleQML TEXT,
				styleSLD TEXT,
				useAsDefault INTEGER,
				description TEXT,
				owner TEXT,
				ui TEXT,
				update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
			)
			"""
		)
		conn.execute(
			"CREATE INDEX IF NOT EXISTS idx_layer_styles_table_name ON layer_styles (f_table_name)"
		)

		for layer_name in layer_names:
			row = conn.execute(
				"SELECT column_name FROM gpkg_geometry_columns WHERE table_name = ?",
				(layer_name,),
			).fetchone()
			geom_col = row[0] if row else "geom"

			count_row = conn.execute(
				f'SELECT COALESCE(MAX("count"), 0) FROM "{layer_name}"'
			).fetchone()
			max_count = int(count_row[0]) if count_row else 0
			if max_count <= 0:
				style_name = "no_node_count"
				description = "No node count > 0 for this layer"
				qml = _build_qgis_no_node_count_qml()
			else:
				style_name = "default"
				description = "Default style added by sim_logging_reader.py"
				qml = _build_qgis_count_ramp_qml(max_count)

			conn.execute(
				"UPDATE layer_styles SET useAsDefault = 0 WHERE f_table_name = ?",
				(layer_name,),
			)
			conn.execute(
				"DELETE FROM layer_styles WHERE f_table_name = ? AND styleName IN (?, ?)",
				(layer_name, "default", "no_node_count"),
			)
			conn.execute(
				"""
				INSERT INTO layer_styles (
					f_table_catalog,
					f_table_schema,
					f_table_name,
					f_geometry_column,
					styleName,
					styleQML,
					styleSLD,
					useAsDefault,
					description,
					owner,
					ui
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					"",
					"",
					layer_name,
					geom_col,
					style_name,
					qml,
					"",
					1,
					description,
					"",
					"",
				),
			)

		conn.commit()
