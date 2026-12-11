import type { Submission } from "../api/problemOcr"
import { TerraVisualReading } from "./TerraVisualReading"

const labels = { figure: "도형·그림", graph: "그래프", table: "표" }

export function VisualCropGallery({ submission, imageUrl }: {
  submission: Submission | null
  imageUrl: string | null
}) {
  const pack = submission?.problem_package
  if (!pack) return null
  const size = pack.coordinate_space?.image_size

  return (
    <>
    <section className="review-section" aria-label="잘라낸 도형·그래프·표">
      <h2>도형·그래프·표 이미지</h2>
      <p className="review-help">원본에서 잘라낸 이미지예요. 필요한 그림과 눈금이 모두 포함됐는지 확인해 주세요.</p>
      {pack.status === "source_only" ? (
        <p className="review-quality-warning" role="status">그림 영역을 확보하지 못했어요. 전체 원본 사진에서 확인해 주세요.</p>
      ) : pack.visuals.length === 0 ? (
        <p className="review-help">검출된 그림 영역이 없어요. 원본에 도형·그래프·표가 있다면 원본 사진에서 확인해 주세요.</p>
      ) : (
        <div className="review-visual-crops">
          {pack.visuals.map((visual, index) => {
            const box = visual.bbox
            const label = `${labels[visual.kind]} ${index + 1}`
            return (
              <figure key={visual.asset_id}>
                {imageUrl && size && box ? (
                  <svg role="img" aria-label={label} viewBox={`${box[0]} ${box[1]} ${box[2] - box[0]} ${box[3] - box[1]}`}
                    style={{ aspectRatio: `${box[2] - box[0]} / ${box[3] - box[1]}` }}>
                    <image href={imageUrl} width={size[0]} height={size[1]} />
                  </svg>
                ) : <p className="review-help">이미지는 문제 자료 다운로드에서 확인해 주세요.</p>}
                <figcaption>{label}</figcaption>
              </figure>
            )
          })}
        </div>
      )}
    </section>
    <TerraVisualReading pack={pack} />
    </>
  )
}
