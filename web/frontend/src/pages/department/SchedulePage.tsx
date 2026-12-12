import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../../api'
import { WEEKDAY_NAMES, addDays, formatClock, formatShortDate, todayKey } from '../../format'
import type { ScheduleDay } from '../../types'
import { DEPARTMENT_NAME } from '../../config'
import { Notice, PageTop, type NoticeState } from '../../ui'

// The web backend opens the slots of this many coming days by itself (SLOT_DAYS)
const OPEN_DAYS = 28
const GENERATION_DAYS = 14

export function SchedulePage() {
  const [schedule, setSchedule] = useState<ScheduleDay[] | null>(null)
  const [dateFrom, setDateFrom] = useState(() => addDays(todayKey(), OPEN_DAYS))
  const [dateTo, setDateTo] = useState(() => addDays(todayKey(), OPEN_DAYS + GENERATION_DAYS - 1))
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<NoticeState | null>(null)

  const closeNotice = useCallback(() => setNotice(null), [])

  useEffect(() => {
    api
      .schedule()
      .then(setSchedule)
      .catch((error) => setNotice({ kind: 'error', text: errorText(error) }))
  }, [])

  async function generate(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    try {
      const { created } = await api.generateSlots(dateFrom, dateTo)
      const range = `${formatShortDate(dateFrom)} – ${formatShortDate(dateTo)}`
      setNotice({
        kind: 'success',
        text:
          created > 0
            ? `${range} arasında ${created} yeni slot oluşturuldu.`
            : `${range} arasında açılacak yeni slot yok.`,
      })
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) })
    } finally {
      setBusy(false)
    }
  }

  const byWeekday = new Map(schedule?.map((day) => [day.weekday, day]))

  return (
    <>
      <main className="main">
        <Notice notice={notice} onClose={closeNotice} />
        <PageTop
          title="Çalışma takvimi"
          description={`${DEPARTMENT_NAME}: haftalık çalışma saatleri ve randevu slotlarının açılması`}
        />
        <section className="card" aria-labelledby="hours-title">
          <h2 id="hours-title">Haftalık çalışma saatleri</h2>
          {schedule === null ? (
            <p className="muted">Yükleniyor…</p>
          ) : (
            <table>
              <tbody>
                {WEEKDAY_NAMES.map((name, weekday) => {
                  const hours = byWeekday.get(weekday)
                  return (
                    <tr key={name}>
                      <td>
                        <b>{name}</b>
                      </td>
                      <td>
                        {hours ? (
                          `${formatClock(hours.start_time)}–${formatClock(hours.end_time)}`
                        ) : (
                          <span className="muted">Çalışma yok</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </section>
      </main>
      <aside className="side" aria-label="Slot aç">
        <h2>Slot aç</h2>
        <form onSubmit={generate}>
          <p className="muted">
            Önümüzdeki dört haftanın slotları kendiliğinden açılır. Daha sonraki günler için tarih
            aralığı seçin. Resmî tatillerde slot açılmaz; daha önce açılmış slotlar ve alınmış
            randevular değişmez.
          </p>
          <div className="form-row">
            <label>
              Başlangıç
              <input
                type="date"
                value={dateFrom}
                min={todayKey()}
                onChange={(event) => setDateFrom(event.target.value)}
                required
              />
            </label>
            <label>
              Bitiş
              <input
                type="date"
                value={dateTo}
                min={dateFrom}
                onChange={(event) => setDateTo(event.target.value)}
                required
              />
            </label>
          </div>
          <button type="submit" className="btn" disabled={busy}>
            {busy ? 'Açılıyor…' : 'Slotları aç'}
          </button>
        </form>
      </aside>
    </>
  )
}
