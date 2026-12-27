import { useEffect, useMemo, useRef, useState } from "react"
import ReactCrop from "react-image-crop"
import type { PercentCrop } from "react-image-crop"
import type { PhotoRegion } from "../types/photoRegion"
import { toPhotoRegion } from "../utils/photoRegion"
import "react-image-crop/dist/ReactCrop.css"

const fullCrop: PercentCrop = { unit: "%", x: 0, y: 0, width: 100, height: 100 }

type PhotoRegionSelectorProps = {
  imageUrl: string
  onChange: (region: PhotoRegion | null) => void
}

export function PhotoRegionSelector({ imageUrl, onChange }: PhotoRegionSelectorProps) {
  const imageRef = useRef<HTMLImageElement>(null)
  // 화면 크기가 바뀌어도 선택 범위를 유지하도록 비율로 저장
  const [crop, setCrop] = useState<PercentCrop>(fullCrop)
  const [imageSize, setImageSize] = useState<[number, number]>([0, 0])
  const [error, setError] = useState("")

  const region = useMemo(
    () => toPhotoRegion(crop, imageSize[0], imageSize[1]),
    [crop, imageSize],
  )

  useEffect(() => {
    onChange(error ? null : region)
  }, [region, error, onChange])

  return (
    <section className="review-region-selector" aria-label="문제 범위 선택">
      <div className="review-region-heading">
        <h3>문제 범위 선택</h3>
        <button type="button" disabled={!region} onClick={() => setCrop({ ...fullCrop })}>
          전체 사진 사용
        </button>
      </div>
      <p id="review-region-help" className="review-help">
        문제 하나만 선택해 주세요~
      </p>
      <div className="review-region-stage" aria-describedby="review-region-help">
        <ReactCrop
          crop={crop}
          onChange={(_, percentCrop) => setCrop(percentCrop)}
          keepSelection
          minWidth={32}
          minHeight={32}
          disabled={!region || !!error}
          ariaLabels={{
            cropArea: "선택 범위 이동",
            nwDragHandle: "왼쪽 위 모서리 조절",
            nDragHandle: "위쪽 테두리 조절",
            neDragHandle: "오른쪽 위 모서리 조절",
            eDragHandle: "오른쪽 테두리 조절",
            seDragHandle: "오른쪽 아래 모서리 조절",
            sDragHandle: "아래쪽 테두리 조절",
            swDragHandle: "왼쪽 아래 모서리 조절",
            wDragHandle: "왼쪽 테두리 조절",
          }}
        >
          <img
            ref={imageRef}
            src={imageUrl}
            alt="범위를 선택할 원본 문제 사진"
            className="review-region-image"
            draggable={false}
            onLoad={(event) => {
              const image = event.currentTarget
              setImageSize([image.naturalWidth, image.naturalHeight])
            }}
            onError={() => setError("사진을 표시하지 못했습니다. 사진을 다시 선택해 주세요.")}
          />
        </ReactCrop>
      </div>
      {error && <p className="review-error" role="alert">{error}</p>}
      {/* 원본을 읽지 못한 경우 선택 범위 대신 오류 표시 */}
    </section>
  )
}
