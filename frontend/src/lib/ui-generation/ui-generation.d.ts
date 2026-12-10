export interface GenerateOptions {
  variant?:
    | 'ui'
    | 'generation'
    | 'text'
    | 'small-text'
    | 'image'
    | 'auto'
    | 'transform'
    | 'scan'
    | 'analyze'
  mode?: 'skeleton' | 'skeleton-texts'
  delay?: number
  build?: number
  to?: HTMLElement
}

export interface GenerateRun {
  finished: Promise<void>
  cancel: () => void
}

export function generate(el: HTMLElement, options?: GenerateOptions): GenerateRun
export function auto(root?: Document | HTMLElement): () => void
export function scan(el: HTMLElement, options?: GenerateOptions): GenerateRun
export function analyze(el: HTMLElement, options?: GenerateOptions): GenerateRun
export function transform(
  oldEl: HTMLElement,
  newEl: HTMLElement,
  options?: GenerateOptions,
): GenerateRun
