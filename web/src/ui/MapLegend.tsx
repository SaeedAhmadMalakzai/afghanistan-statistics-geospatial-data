import { useState } from "react";
import type { Choropleth, Indicator, Lang } from "../api";
import { num } from "../format";
import { t } from "../i18n";
import { hasMap, type Classes } from "../lib";
import { IPC_COLORS } from "../map/style";
import { Legend } from "./Legend";
import { SourceChip } from "./SourceChip";
import { StatName } from "./StatPicker";

type Props = {
  lang: Lang; indicator: Indicator | null; ch: Choropleth | null; cls: Classes | null; level: 1 | 2;
  /** The food insecurity overlay hides the shading, so its phase key is shown instead. */
  ipc: boolean;
  /** Returns the panel to the statistic view. */
  onStat: () => void;
};

/** A small key on the map that keeps the statistic in sight while the panel shows something else. */
export function MapLegend({ lang, indicator: ind, ch, cls, level, ipc, onStat }: Props) {
  // While its source record is open the key is lifted above the phone's sheet, so the record can run down over it.
  const [srcOpen, setSrcOpen] = useState(false);
  if (ipc) {
    return (
      <figure className="map-legend" aria-labelledby="ml-ipc">
        <figcaption id="ml-ipc" className="ml-head">{t(lang, "l_ipc")}</figcaption>
        <ul className="ipc-keys ml-ipc">
          {IPC_COLORS.map((c, i) => <li key={c}><i style={{ background: c }} />{num(i + 1, 0, lang)} {t(lang, `ipc${i + 1}`)}</li>)}
        </ul>
      </figure>
    );
  }
  if (!ind) return null;
  const current = ch && cls && ch.level === level && ch.indicator.indicator_id === ind.indicator_id ? { ch, cls } : null;
  return (
    <figure className={`map-legend${current && !current.cls.ipc ? " has-bar" : ""}${srcOpen ? " src-open" : ""}`} aria-labelledby="ml-title">
      <figcaption>
        <button id="ml-title" type="button" className="ml-title" onClick={onStat}><StatName ind={ind} lang={lang} /></button>
      </figcaption>
      {current ? <Legend compact lang={lang} {...current} /> : !hasMap(ind) && <p className="ml-note">{t(lang, "covNational")}</p>}
      {current?.ch.provenance && <div className="ml-src"><SourceChip p={current.ch.provenance} lang={lang} onOpenChange={setSrcOpen} /></div>}
    </figure>
  );
}
