import React, { useState, useCallback, useEffect } from 'react';
import useEmblaCarousel from 'embla-carousel-react';
import styled, { css } from 'styled-components';
import { Flex } from 'rebass/styled-components';
import Text from 'components/common/text';
import theme from 'styles/theme';
import DarkCard from 'components/common/dark-slider/dark-card';
import { breakpoints } from 'styles/media';
import { ArrowLeft, ArrowRight } from 'components/common/slider/styles';
import { rem } from 'polished';
import { PagerList } from 'components/common/slider/styles';
import { mockDarkSliderData } from 'pages/api/mocks';
import { wordpressImage } from 'lib/wordpress-image';
import image from 'next/image';

const Container = styled.section`
	background-color: ${theme.colors.brown};
	padding: ${rem(86)} ${rem(24)} ${rem(65)} ${rem(24)};

	@media only screen and (min-width: ${breakpoints.tablet}) {
		padding: ${rem(105)} ${rem(24)};
	}
`;

const EmblaContainer = styled.div`
	display: flex;
	margin-bottom: ${rem(15)};

	@media only screen and (min-width: ${breakpoints.tablet}) {
		margin-bottom: 0;
		flex-direction: row;
	}
`;

const EmblaParent = styled.div`
	overflow: visible;
`;

const StyledDarkCard = styled(DarkCard)`
	margin-right: ${rem(30)};
	@media only screen and (min-width: ${breakpoints.tablet}) {
		div img {
			transition: width 0.5s ease !important;
			transition: height 0.5s ease !important;
			width: ${rem(980)} !important;
			height: ${rem(466)} !important;
		}
	}
`;

const StyledPagerList = styled(PagerList)`
	li {
		color: ${theme.colors.tan};

		a {
			padding: 0 ${rem(16)} ${rem(14)} ${rem(16)};

			:last-child {
				padding-right: 0;
			}
		}

		&.selected {
			text-shadow: ${rem(0)} ${rem(0)} ${rem(1)} ${theme.colors.tan};
		}
	}

	:after {
		left: 0;
		width: ${({ lineWidth }) => lineWidth || `77%`};
	}
	@media only screen and (min-width: ${breakpoints.tablet}) {
		width: ${rem(375)};
		justify-content: flex-end;
	}
`;

const useCustomCarousel = () => {
	const [currentIndex, setSelectedIndex] = useState(0);

	const [emblaRef, emblaApi] = useEmblaCarousel({
		align: 'center',
		skipSnaps: false,
	});
	const [prevBtnEnabled, setPrevBtnEnabled] = useState(false);
	const [nextBtnEnabled, setNextBtnEnabled] = useState(false);

	const scrollPrev = useCallback(() => emblaApi && emblaApi.scrollPrev(), [emblaApi]);
	const scrollNext = useCallback(() => emblaApi && emblaApi.scrollNext(), [emblaApi]);
	const onSelect = useCallback(() => {
		if (!emblaApi) return;
		setPrevBtnEnabled(emblaApi.canScrollPrev());
		setNextBtnEnabled(emblaApi.canScrollNext());
		setSelectedIndex(emblaApi.selectedScrollSnap());
	}, [emblaApi]);

	useEffect(() => {
		if (!emblaApi) return;
		emblaApi.on('select', onSelect);
		onSelect();
	}, [emblaApi, onSelect]);

	return {
		currentIndex,
		setSelectedIndex,
		prevBtnEnabled,
		setPrevBtnEnabled,
		nextBtnEnabled,
		setNextBtnEnabled,
		scrollPrev,
		scrollNext,
		onSelect,
		emblaRef,
		emblaApi,
	};
};

const convertToPercentages = (_, idx, arr) => {
	return `${((idx + 1) / arr.length) * 100}%`;
};

const DEFAULT_SLIDES = [
	{
		image: {
			sourceUrl:
				'https://live-nishi-design-studio.pantheonsite.io/wp-content/uploads/2022/04/renderings.jpeg',
		},
		caption: 'Renderings',
	},
	{
		image: {
			sourceUrl:
				'https://live-nishi-design-studio.pantheonsite.io/wp-content/uploads/2022/04/project-management-scaled.jpeg',
		},
		caption: 'Project Management',
	},
	{
		image: {
			sourceUrl:
				'https://live-nishi-design-studio.pantheonsite.io/wp-content/uploads/2022/04/room-boards-approval-scaled.jpeg',
		},
		caption: 'Room Boards Approval',
	},
	{
		image: {
			sourceUrl:
				'https://live-nishi-design-studio.pantheonsite.io/wp-content/uploads/2022/04/design-book-scaled.jpeg',
		},
		caption: 'Design Book',
	},
	{
		image: {
			sourceUrl:
				'https://live-nishi-design-studio.pantheonsite.io/wp-content/uploads/2022/04/space-planning-scaled.jpeg',
		},
		caption: 'Space Planning',
	},
	{
		image: {
			sourceUrl:
				'https://live-nishi-design-studio.pantheonsite.io/wp-content/uploads/2022/04/trade-partners-100s-more-scaled.jpeg',
		},
		caption: 'Trading Partners + 100s More',
	},
];

const DarkSlider = ({
	processTitle: title,
	processDescription: description,
	processImages: images,
	useDefaults = false,
}) => {
	const { currentIndex, scrollPrev, scrollNext, emblaRef, emblaApi } =
		useCustomCarousel();
	// An empty image slot renders nothing, so a slide with no photo is left out.
	const photoSlides = images?.filter((slide) => wordpressImage(slide?.image));
	const pagerMap = photoSlides && photoSlides.map(convertToPercentages);
	const processImages = useDefaults ? DEFAULT_SLIDES : photoSlides;
	return (
		<>
			<Container>
				<Flex
					flexDirection={['column', 'column', 'row']}
					justifyContent="space-between"
					alignItems="center"
					mb={[rem(20), rem(20), rem(30)]}
					maxWidth={[null, null, rem(890)]}
					px={[rem(20), rem(20), 'initial']}
					ml="auto"
					mr="auto"
				>
					<Text
						css={{ whiteSpace: 'nowrap' }}
						variant="highlight"
						color={theme.colors.tan}
						mr={rem(24)}
						mb={[rem(30)]}
					>
						{title}
					</Text>
					{/* <Text
						textAlign={['center', 'center', 'initial']}
						maxWidth={rem(709)}
						variant="body"
						color={theme.colors.tan}
					>
						{description}
					</Text> */}
				</Flex>
				<EmblaParent className="embla" ref={emblaRef}>
					<EmblaContainer className="embla__container">
						{processImages &&
							processImages.map(({ image }, idx) => (
								<StyledDarkCard
									className={idx === currentIndex && 'active'}
									key={`idx-${idx}`}
									src={image.sourceUrl}
								/>
							))}
					</EmblaContainer>
				</EmblaParent>
				<Flex
					flexDirection={['column', 'column', 'row']}
					alignItems="center"
					mb={[rem(70), rem(70), rem(60)]}
					maxWidth={[null, null, rem(890)]}
					px={[rem(20), rem(20), 'initial']}
					ml="auto"
					mr="auto"
				>
					<Text
						css={{ whiteSpace: 'nowrap' }}
						variant="highlight"
						color={theme.colors.tan}
						mr={rem(24)}
					>
						{`0${currentIndex + 1}`}
					</Text>
					<Text
						textAlign={['center', 'center', 'initial']}
						maxWidth={rem(709)}
						variant={['processTitle']}
						color={theme.colors.orange}
					>
						{`${processImages[currentIndex]?.caption || ''}`}
					</Text>
				</Flex>
				<Flex
					justifyContent={['flex-end', 'flex-end', 'space-between']}
					alignItems={['initial', 'initial', 'center']}
					flexDirection={['column-reverse', 'column-reverse', 'row']}
					maxWidth={[rem(242), rem(242), rem(890)]}
					margin="0 auto"
				>
					<Flex
						justifyContent={['flex-end', 'flex-end', 'initial']}
						mt={[rem(25), rem(25), 'initial']}
						mb={rem(24)}
					>
						<ArrowLeft onClick={scrollPrev} />
						<ArrowRight active className="embla__next" onClick={scrollNext} />
					</Flex>
					<Flex
						width={['fit-content', 'fit-content', 'initial']}
						flexDirection="column"
						ml="auto"
					>
						<StyledPagerList lineWidth={pagerMap[currentIndex]}>
							{processImages &&
								processImages.map(({ image }, idx) => {
									return (
										<li
											key={`idx-${idx}`}
											className={idx === currentIndex ? 'selected' : ''}
										>
											<a onClick={() => emblaApi.scrollTo(idx)}>{`0${idx + 1}`}</a>
										</li>
									);
								})}
						</StyledPagerList>
					</Flex>
				</Flex>
			</Container>
		</>
	);
};

export default DarkSlider;
DarkSlider.displayName = 'DarkSlider';
