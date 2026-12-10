"""
Walker Delta layout switch for the V5 labs: the legacy layout or the Ballard design.

Every Walker Delta lab sets `WALKER_LAYOUT` at the top of its configuration cell, and adds
`**walker_delta_layout(WALKER_LAYOUT)` to the `constellation_property` of its shell:

    WALKER_LAYOUT = "ballard"  # "legacy" or "ballard"
    ...
    "constellation_property": {
        "identifier": "IRIS2",
        ...
        **walker_delta_layout(WALKER_LAYOUT),
    },

Both layouts keep the same number of planes, satellites per plane, inclination and altitude.
They only differ by how the planes are phased against each other (T satellites, P planes,
Q = T / P satellites per plane, plane k = 0 .. P - 1):

- "legacy": the planes are spread over 360°, and when `phase_difference_between_satellites`
  is True, the odd planes are shifted by half a slot (180 / Q degrees). No `design` block.
- "ballard": a Ballard Delta layout (`design: {method: ballard, mode: layout}`). satComTopology
  picks the Walker phasing factor F, plane k being shifted by 360 F k / T degrees, that minimises
  the worst-case coverage gap of this exact geometry. `phase_difference_between_satellites` is
  then ignored. The search takes a few seconds when the simulation loads (about 2 s for
  Starlink Group 2, 720 satellites).

`describe_walker_layouts(lab_config)` prints the layout of each Walker Delta shell of a
configuration, with the F chosen by Ballard.
"""

from sat_com_constellation.models import WalkerConstellationProperty, WalkerDeltaConstellation

WALKER_LAYOUTS = ("legacy", "ballard")


def walker_delta_layout(layout: str = "legacy", min_elevation_deg: float = 10.0) -> dict:
    """
    Entries to add to the `constellation_property` of a Walker Delta shell.

    Args:
        layout: "legacy" (nothing to add) or "ballard" (a Ballard Delta `design` block).
        min_elevation_deg: Ballard only: the minimum elevation of a ground user, used to compute
            the coverage the phasing factor F is optimised for.
    """
    if layout == "legacy":
        return {}
    if layout == "ballard":
        return {"design": {"method": "ballard", "mode": "layout", "min_elevation_deg": min_elevation_deg}}
    raise ValueError(f"Unknown Walker layout {layout!r}: {', '.join(WALKER_LAYOUTS)}")


def describe_walker_layouts(config: dict) -> str:
    """One line per Walker Delta shell of `config`: its layout, and the Ballard phasing factor F."""
    lines = []
    for shell in config.get("walker_shells", []):
        if shell.get("type") != "delta":
            continue
        constellation_property = WalkerConstellationProperty(**shell["constellation_property"])
        planes = constellation_property.amount_of_orbit_plane
        per_plane = constellation_property.amount_of_satellite_per_orbit_plane
        total = planes * per_plane
        name = constellation_property.identifier
        if constellation_property.design is None and constellation_property.phasing_factor is None:
            shift = 180.0 / per_plane if constellation_property.phase_difference_between_satellites else 0.0
            lines.append(f"{name}: legacy layout, {planes} planes x {per_plane}, odd planes shifted by {shift:.2f}°")
            continue
        # Same computation as the simulation: the Ballard search runs when the constellation is built.
        constellation = WalkerDeltaConstellation(constellation_property)
        phasing_factor = constellation.phasing_factor
        line = (
            f"{name}: Ballard layout {total}/{planes}/{phasing_factor}, "
            f"plane k shifted by {360.0 * phasing_factor / total:.2f}° x k"
        )
        if constellation.design_result is not None:
            line += f", worst-case coverage range {constellation.design_result.max_coverage_range_deg:.2f}°"
        lines.append(line)
    return "\n".join(lines) or "no Walker Delta shell"
