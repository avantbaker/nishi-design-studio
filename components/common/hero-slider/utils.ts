import { wordpressImage } from 'lib/wordpress-image';

const root = "https://live-nishi-design-studio.pantheonsite.io/";
const path = "wp-content/uploads/2022/03/";
const image = "spaces-slide-image.png";
const DEFAULT_IMG = `${root}${path}${image}`;

// Spaces as the hero slider and Space cards show them. `image` is the Space's
// featured image, or null when its image slot is empty.
export const normalizePosts = (posts = []) => {
  if (!posts || !(posts.length > 0)) return;
  return posts.map(({ space, ...rest }) => {
    const CV = space || rest;
    const spaceInfo = CV?.spaceInformation;
    const result = {
      title: CV?.title || "New Space",
      location: spaceInfo?.spaceLocation || "Atlanta, GA",
      year: spaceInfo?.spaceYear || spaceInfo?.year || "2024",
      category: CV?.categories?.nodes?.[0]?.name || "Uncategorized",
      slug: CV?.slug || "spaces",
      image: wordpressImage(spaceInfo?.spaceFeaturedImage),
      href: CV?.slug || DEFAULT_IMG,
    };
    return result;
  });
};
