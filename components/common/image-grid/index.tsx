import useMediaQuery from "hooks/use-media-query";
import Image from "next/image";
import { rem } from "polished";
import MasonryGrid from "react-masonry-css";
import { SRLWrapper } from "simple-react-lightbox";
import styled from "styled-components";
import { breakpoints, queries } from "styles/media";
import { wordpressImage } from "lib/wordpress-image";

const Container = styled.section`
  position: relative;
  max-width: ${rem(1076)};
  margin: 0 auto;
  width: 100vw;

  img {
    object-fit: cover;
    transition transform 0.5s ease-in-out;

    :hover {
      transform: scale(1.05);
    }
  }

  .my-masonry-grid {
    display: -webkit-box; /* Not needed if autoprefixing */
    display: -ms-flexbox; /* Not needed if autoprefixing */
    display: flex;
    width: auto;

    > div {
      display: flex;
      flex-direction: column;
    }
  }

  .my-masonry-grid_column > div {
    margin-bottom: ${rem(3)} !important;
  }

  @media only screen and (min-width: ${breakpoints.mobileLarge}) {
    width: initial;
    .my-masonry-grid {
      margin-left: -${rem(25)}; /* gutter size offset */
    }
    /* Style your items */
    .my-masonry-grid_column > div {
      margin-bottom: ${rem(25)} !important;
    }

    .my-masonry-grid_column {
      padding-left: ${rem(25)}; /* gutter size */
      background-clip: padding-box;
    }
  }
`;

const ImgWrapper = styled("div")`
  position: relative;
  width: 100%;
  min-height: ${({ isMobileLarge, height }) =>
    !isMobileLarge ? "205px" : `${height}px`};
`;

const breakpointColumnsObj = {
  default: 3,
  640: 1,
};

const clickSide = () => {
  setTimeout(() => {
    const wrapper = document.querySelectorAll(`.SRLElementWrapper > img`);
    if (wrapper && wrapper.length > 0) {
      const image = wrapper[0] as HTMLElement;
      image.click();
    }
  }, 100);
};

const callbacks = {
  onLightboxOpened: clickSide,
  onSlideChange: clickSide,
};

const ConditionalSRLWrapper = ({ shouldWrap, children, ...rest }) => {
  if (!shouldWrap) return <>{children}</>;
  return (
    <SRLWrapper {...rest} style={{ width: "100%" }}>
      {children}
    </SRLWrapper>
  );
};
// `images` are the grid's rows: a WordPress image field and the tile's size.
// A row whose image slot is empty renders nothing.
export default function ImageGrid({
  images,
  wrap = true,
  slotName = undefined,
  ...rest
}) {
  const isMobileLarge = useMediaQuery(queries.minMobileLarge);
  return images ? (
    <ConditionalSRLWrapper callbacks={callbacks} shouldWrap={wrap}>
      <Container {...rest}>
        <MasonryGrid
          breakpointCols={breakpointColumnsObj}
          className="my-masonry-grid"
          columnClassName="my-masonry-grid_column"
        >
          {images.map(({ image, width, height }, idx) => {
            const photo = wordpressImage(image);
            return photo ? (
              <ImgWrapper
                key={`image-${idx}`}
                isMobileLarge={isMobileLarge}
                width={width}
                height={height}
                data-image-slot={slotName}
              >
                <Image quality="100" layout="fill" src={photo.src} />
              </ImgWrapper>
            ) : null;
          })}
        </MasonryGrid>
      </Container>
    </ConditionalSRLWrapper>
  ) : null;
}
