import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Plugins } from '../Plugins';
import { renderWithRouter } from '../../utils/testUtils';

describe('Plugins', () => {
  it('renders the specialized plugin catalog and sets metadata', () => {
    renderWithRouter(<Plugins />, { route: '/plugins', path: '/plugins', useProvider: false });

    expect(screen.getByRole('heading', { name: /Choose the focused AF plugin/i })).toBeInTheDocument();
    expect(screen.getByText('AF Web App Builder')).toBeInTheDocument();
    expect(screen.getByText('AF Security Engineer')).toBeInTheDocument();
    expect(screen.getByText('AF Marketing, SEO & Growth')).toBeInTheDocument();
    expect(screen.getByText(/Plugins, bundles, and workflows serve different decisions/i)).toBeInTheDocument();
    expect(document.title).toContain('AF Specialized Plugins');
    expect(document.querySelector('meta[name="description"]')).toHaveAttribute(
      'content',
      expect.stringContaining('specialized plugin'),
    );
  });
});
