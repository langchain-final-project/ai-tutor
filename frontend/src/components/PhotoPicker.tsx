import { useRef, useState } from "react"
import type { ChangeEvent, DragEvent, ReactNode } from "react"
import { QuestionDialog } from "../QuestionDialog"
import { StudentIcon } from "../StudentIcon"
import { PhotoViewer } from "./PhotoViewer"
import type { ProblemLayout } from "../types/problemLayout"

const acceptedTypes = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
])

type PhotoPickerProps = {
  onSelect: (file: File) => boolean
  imageUrl: string | null
  disabled?: boolean
  photoContent?: ReactNode
  layout?: ProblemLayout | null
  photoNotice?: ReactNode
  retakeRequired?: boolean
}

export function PhotoPicker({
  onSelect,
  imageUrl,
  disabled = false,
  photoContent,
  layout = null,
  photoNotice,
  retakeRequired = false,
}: PhotoPickerProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const cameraInputRef = useRef<HTMLInputElement>(null)
  const dragDepthRef = useRef(0)

  const [sourceOpen, setSourceOpen] = useState(false)
  const [error, setError] = useState("")
  const [dragging, setDragging] = useState(false)

  function acceptPhoto(nextFile: File | undefined) {
    if (!nextFile || disabled) return

    if (nextFile.size > 30 * 1024 * 1024) {
      setError("사진은 30MB 이하로 선택해 주세요.")
      return
    }

    if (nextFile.type && !acceptedTypes.has(nextFile.type)) {
      setError("JPG, PNG, WebP 사진을 선택해 주세요.")
      return
    }

    if (!onSelect(nextFile)) return

    setError("")
  }

  function selectPhoto(event: ChangeEvent<HTMLInputElement>) {
    const nextFile = event.currentTarget.files?.[0]
    // 같은 사진을 다시 골라도 change 이벤트가 발생하게 합니다.
    event.currentTarget.value = ""
    acceptPhoto(nextFile)
  }

  function enterDrag(event: DragEvent<HTMLDivElement>) {
    if (!event.dataTransfer.types.includes("Files")) return
    event.preventDefault()
    dragDepthRef.current += 1
    if (!disabled) setDragging(true)
  }

  function leaveDrag() {
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
    if (!dragDepthRef.current) setDragging(false)
  }

  function dropPhoto(event: DragEvent<HTMLDivElement>) {
    if (!event.dataTransfer.types.includes("Files")) return
    event.preventDefault()
    dragDepthRef.current = 0
    setDragging(false)
    if (disabled) return
    if (event.dataTransfer.files.length !== 1) {
      setError("문제 사진을 한 장씩 선택해 주세요.")
      return
    }
    acceptPhoto(event.dataTransfer.files[0])
  }

  return (
    <div
      className={`review-photo-picker${dragging && !disabled ? " is-dragging" : ""}`}
      onDragEnter={enterDrag}
      onDragLeave={leaveDrag}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return
        event.preventDefault()
        event.dataTransfer.dropEffect = disabled ? "none" : "copy"
      }}
      onDrop={dropPhoto}
    >
      {dragging && !disabled && <div className="review-drop-hint" aria-hidden="true">사진을 놓아 선택하세요</div>}
      {imageUrl ? (
      photoContent ?? <PhotoViewer
        key={imageUrl}
        imageUrl={imageUrl}
        layout={layout}
        onError={() => {
          setError(
            "사진을 표시할 수 없습니다. 다른 사진을 선택해 주세요.",
          )
        }}
      />
      ) : (
        <button type="button" className="review-photo-placeholder review-photo-upload" disabled={disabled} onClick={() => setSourceOpen(true)}>
          <span>사진을 이곳에 올려주세요</span>
          <StudentIcon name="image-plus"/>
          <p className="review-photo-drop-help">PC에서는 사진을 이곳에 끌어놓아도 돼요.</p>
          <p>JPG·PNG·WebP · 최대 30MB</p>
        </button>
      )}

      {photoNotice}

      {imageUrl && <button type="button" className="q-text-button" disabled={disabled} onClick={() => setSourceOpen(true)}>{retakeRequired ? '다른 사진 선택 또는 촬영' : '문제 사진 바꾸기'}</button>}
      <QuestionDialog open={sourceOpen} title="문제 사진 올리기" locked={disabled} close={() => setSourceOpen(false)}>
        <div className="review-photo-actions">
          <button type="button" disabled={disabled} onClick={() => { setSourceOpen(false); fileInputRef.current?.click(); }}>사진 선택</button>
          <button type="button" disabled={disabled} onClick={() => { setSourceOpen(false); cameraInputRef.current?.click(); }}>사진 촬영</button>
        </div>
      </QuestionDialog>

      <input
        ref={fileInputRef}
        type="file"
        disabled={disabled}
        accept="image/jpeg,image/png,image/webp"
        onChange={selectPhoto}
        hidden
      />

      <input
        ref={cameraInputRef}
        type="file"
        disabled={disabled}
        accept="image/jpeg,image/png,image/webp"
        capture="environment"
        onChange={selectPhoto}
        hidden
      />

      {error && (
        <p className="review-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
