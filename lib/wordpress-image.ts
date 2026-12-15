// A WordPress image field as WPGraphQL returns it: a media item, or null when
// the image slot is empty. Query `mediaDetails { width height }` only where
// the layout needs the dimensions.
export interface WordPressImageField {
	sourceUrl?: string | null;
	mediaDetails?: { width?: number | null; height?: number | null } | null;
}

// What Next's image component needs to show the photo.
export interface ImageSource {
	src: string;
	width?: number;
	height?: number;
}

// Turns a WordPress image field into what Next's image component needs, or
// null when the slot is empty, so the caller renders nothing.
export function wordpressImage(field?: WordPressImageField | null): ImageSource | null {
	const src = field?.sourceUrl?.trim();
	if (!src) return null;
	const { width, height } = field.mediaDetails ?? {};
	return width && height ? { src, width, height } : { src };
}
